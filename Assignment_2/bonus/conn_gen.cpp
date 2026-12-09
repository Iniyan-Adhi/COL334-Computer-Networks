#include <sys/socket.h>
#include <sys/resource.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <csignal>
#include <cerrno>
#include <cstring>
#include <cstdlib>
#include <chrono>
#include <string>
#include <vector>
#include <iostream>

static const char* DEFAULT_HOST = "127.0.0.1";
static const int   DEFAULT_PORT = 5000;
static const int   PROGRESS_EVERY = 1000;

static volatile sig_atomic_t stop_flag = 0;

static void on_signal(int) {
    stop_flag = 1;
}

static void raise_fd_limit(long target) {
    struct rlimit rl;

    if (getrlimit(RLIMIT_NOFILE, &rl) < 0) {
        std::cout << "warning: getrlimit: " << strerror(errno) << std::endl;
        return;
    }

    rlim_t want = static_cast<rlim_t>(target) + 64;

    if (rl.rlim_max != RLIM_INFINITY && want > rl.rlim_max)
        want = rl.rlim_max;

    if (want > rl.rlim_cur) {
        struct rlimit next = rl;
        next.rlim_cur = want;

        if (setrlimit(RLIMIT_NOFILE, &next) < 0)
            std::cout << "warning: setrlimit: " << strerror(errno) << std::endl;
    }

    getrlimit(RLIMIT_NOFILE, &rl);

    std::cout << "RLIMIT_NOFILE: soft=" << rl.rlim_cur
              << " hard=" << rl.rlim_max << std::endl;

    if (rl.rlim_cur != RLIM_INFINITY &&
        rl.rlim_cur < static_cast<rlim_t>(target) + 64) {
        std::cout << "warning: soft limit is below the " << target
                  << " connections requested." << std::endl;
        std::cout << "         Raise kern.maxfilesperproc and retry."
                  << std::endl;
    }
}

static std::vector<std::string> split_csv(const std::string& in) {
    std::vector<std::string> out;
    size_t start = 0;

    while (start <= in.size()) {
        size_t comma = in.find(',', start);

        if (comma == std::string::npos) {
            if (start < in.size()) out.push_back(in.substr(start));
            break;
        }

        if (comma > start) out.push_back(in.substr(start, comma - start));
        start = comma + 1;
    }

    return out;
}

static bool fill_addr(sockaddr_in& addr, const std::string& ip, int port) {
    std::memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(static_cast<uint16_t>(port));
    return inet_pton(AF_INET, ip.c_str(), &addr.sin_addr) == 1;
}

static std::vector<std::string> usable_sources(
    const std::vector<std::string>& candidates
) {
    std::vector<std::string> usable;

    for (const std::string& src : candidates) {
        sockaddr_in addr;

        if (!fill_addr(addr, src, 0)) {
            std::cout << "source " << src << " is not a valid IPv4 address; skipping"
                      << std::endl;
            continue;
        }

        int fd = socket(AF_INET, SOCK_STREAM, 0);
        if (fd < 0) {
            std::cout << "socket: " << strerror(errno) << std::endl;
            continue;
        }

        if (::bind(fd, (sockaddr*)&addr, sizeof(addr)) < 0) {
            std::cout << "source " << src << " unusable ("
                      << strerror(errno) << "); skipping" << std::endl;
            close(fd);
            continue;
        }

        close(fd);
        usable.push_back(src);
    }

    return usable;
}

static void explain(int err) {
    if (err == EADDRNOTAVAIL || err == EADDRINUSE) {
        std::cout << "         four-tuple exhaustion: add another lo0 alias, widen"
                  << std::endl;
        std::cout << "         net.inet.ip.portrange, or wait for TIME_WAIT to drain."
                  << std::endl;
    } else if (err == EMFILE || err == ENFILE) {
        std::cout << "         descriptor limit: raise kern.maxfiles and"
                  << std::endl;
        std::cout << "         kern.maxfilesperproc." << std::endl;
    } else if (err == ECONNREFUSED) {
        std::cout << "         server refused: check it is listening, and that its"
                  << std::endl;
        std::cout << "         listen() backlog is large enough." << std::endl;
    } else if (err == ETIMEDOUT) {
        std::cout << "         handshake timed out: the accept queue is probably"
                  << std::endl;
        std::cout << "         overflowing; raise the backlog and kern.ipc.somaxconn."
                  << std::endl;
    }
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cout << "usage: " << argv[0]
                  << " <count> [host] [port] [src_ip,src_ip,...]" << std::endl;
        return 2;
    }

    long target = std::atol(argv[1]);

    if (target <= 0) {
        std::cout << "count must be a positive integer" << std::endl;
        return 2;
    }

    const char* host = (argc > 2) ? argv[2] : DEFAULT_HOST;
    int port = (argc > 3) ? std::atoi(argv[3]) : DEFAULT_PORT;

    std::vector<std::string> sources;

    if (argc > 4) {
        sources = split_csv(argv[4]);
    } else {
        sources = { "127.0.0.1", "127.0.0.2", "127.0.0.3" };
    }

    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);
    signal(SIGPIPE, SIG_IGN);

    std::cout << "conn_gen pid " << getpid() << std::endl;

    raise_fd_limit(target);

    sources = usable_sources(sources);

    if (sources.empty()) {
        std::cout << "no usable source addresses; add loopback aliases first"
                  << std::endl;
        return 1;
    }

    std::cout << "source addresses:";
    for (const std::string& s : sources) std::cout << " " << s;
    std::cout << std::endl;

    std::cout << "target: " << target << " idle connections to "
              << host << ":" << port << std::endl << std::endl;

    sockaddr_in server{};

    if (!fill_addr(server, host, port)) {
        std::cout << "invalid server address: " << host << std::endl;
        return 1;
    }

    std::vector<int> conns;
    conns.reserve(static_cast<size_t>(target));

    int failed_err = 0;
    long failed_at = -1;
    std::string failed_src;

    auto started = std::chrono::steady_clock::now();

    for (long i = 0; i < target; i++) {
        const std::string& src = sources[static_cast<size_t>(i) % sources.size()];

        int fd = socket(AF_INET, SOCK_STREAM, 0);

        if (fd < 0) {
            failed_err = errno;
            failed_at = i;
            failed_src = src;
            break;
        }

        sockaddr_in local;
        fill_addr(local, src, 0);

        if (::bind(fd, (sockaddr*)&local, sizeof(local)) < 0) {
            failed_err = errno;
            failed_at = i;
            failed_src = src;
            close(fd);
            break;
        }

        if (connect(fd, (sockaddr*)&server, sizeof(server)) < 0) {
            failed_err = errno;
            failed_at = i;
            failed_src = src;
            close(fd);
            break;
        }

        conns.push_back(fd);

        if (conns.size() % PROGRESS_EVERY == 0)
            std::cout << conns.size() << " established" << std::endl;
    }

    auto elapsed = std::chrono::duration<double>(
        std::chrono::steady_clock::now() - started).count();

    std::cout << std::endl
              << "established " << conns.size() << " of " << target
              << " in " << elapsed << "s" << std::endl;

    if (failed_at >= 0) {
        std::cout << "stopped at connection " << (failed_at + 1)
                  << " from " << failed_src << ": "
                  << strerror(failed_err) << std::endl;
        explain(failed_err);
    }

    std::cout << std::endl
              << "pid " << getpid() << " holding " << conns.size()
              << " idle connections. Ctrl-C to release." << std::endl;

    while (!stop_flag)
        pause();

    std::cout << std::endl << "releasing " << conns.size()
              << " connections" << std::endl;

    for (int fd : conns)
        close(fd);

    return 0;
}
