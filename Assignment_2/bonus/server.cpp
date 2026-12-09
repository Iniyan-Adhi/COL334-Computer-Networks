#include <sys/socket.h>
#include <sys/event.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <cerrno>
#include <cstring>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <iostream>
#include <sstream>
#include <map>
#include <set>
#include <algorithm>

int order_id = 0;
std::uint64_t next_connection_id = 1;

struct Conn {
    int fd;
    std::uint64_t connection_id;
    std::string acc;
    std::string user;
    bool logged_in = false;
    bool sub_jnst  = false;
    bool sub_imct  = false;
    int role = 0;
};

struct Order {
    int id;
    std::uint64_t owner_connection_id;
    std::string stock;
    std::string side;
    int quantity;
    int price;
};

// Find the fd of the currently connected client with the given connection id.
static int fd_for_connection(
    const std::map<int, Conn>& conns,
    std::uint64_t connection_id
) {
    for (const auto& [fd, c] : conns) {
        if (c.connection_id == connection_id)
            return fd;
    }
    return -1;
}

static bool send_all(int fd, const char* data, size_t len) {
    size_t off = 0;

    while (off < len) {
        ssize_t w = send(fd, data + off, len - off, 0);

        if (w < 0) {
            if (errno == EINTR)
                continue;
            return false;
        }

        if (w == 0)
            return false;

        off += static_cast<size_t>(w);
    }

    return true;
}

// Send a TRADE line to every connection subscribed to this instrument.
static void broadcast_trade(
    std::map<int, Conn>& conns,
    const std::string& stock,
    int quantity,
    int price
) {
    std::string msg = "TRADE " + stock + " " + std::to_string(quantity)
                    + " " + std::to_string(price) + "\n";

    for (auto& [fd, c] : conns) {
        bool watching = (stock == "JNST") ? c.sub_jnst : c.sub_imct;
        if (watching)
            send_all(fd, msg.data(), msg.size());
    }
}

std::string place_order(
    std::uint64_t owner_connection_id,
    const std::string& stock,
    const std::string& side,
    int quantity,
    int price,
    std::map<int, Order>& orders,
    std::map<int, Conn>& conns
) {
    const std::string opp = (side == "BUY") ? "SELL" : "BUY";
    int rem = quantity;

    // An order gets a unique ID while the server is running.
    // The order records the connection that submitted it, not the username.
    int id = ++order_id;

    std::string out =
        "ORDER_ACCEPTED " + std::to_string(id) + "\n";

    while (rem > 0) {
        // Time priority: smaller order ID means older resting order.
        auto match = orders.end();

        for (auto it = orders.begin(); it != orders.end(); ++it) {
            const Order& o = it->second;

            if (o.stock == stock &&
                o.side == opp &&
                o.price == price) {
                match = it;
                break;
            }
        }

        if (match == orders.end())
            break;

        Order& matched = match->second;
        int trd = std::min(rem, matched.quantity);

        rem -= trd;
        matched.quantity -= trd;

        // Notify the connection that originally submitted the resting order.
        // If that exact connection has disconnected, no BOUGHT/SOLD is sent.
        int matched_fd =
            fd_for_connection(conns, matched.owner_connection_id);

        if (matched_fd != -1) {
            std::string note =
                (opp == "BUY" ? "BOUGHT " : "SOLD ")
                + stock + " "
                + std::to_string(trd) + " "
                + std::to_string(price) + "\n";

            send_all(matched_fd, note.data(), note.size());
        }

        if (matched.quantity == 0)
            orders.erase(match);

        // Notify the connection that submitted the incoming order.
        out +=
            (side == "BUY" ? "BOUGHT " : "SOLD ")
            + stock + " "
            + std::to_string(trd) + " "
            + std::to_string(price) + "\n";

        // Notify all subscribed market-data connections.
        broadcast_trade(conns, stock, trd, price);
    }

    // Any remaining quantity stays associated with THIS connection.
    if (rem > 0) {
        orders[id] = Order{
            id,
            owner_connection_id,
            stock,
            side,
            rem,
            price
        };
    }

    return out;
}

std::string parsing(
    const std::string& input,
    Conn& conn,
    std::set<std::string>& active_users,
    bool& quit,
    std::map<int, Order>& orders,
    std::map<int, Conn>& connections
) {
    std::istringstream ss(input);
    std::string op;
    ss >> op;

    if (op == "LOGIN") {
        if (conn.role == 2)
            return "ERROR LOGIN not permitted for market-data clients\n";

        std::string user;
        std::getline(ss, user);

        if (!user.empty() && user[0] == ' ')
            user.erase(0, 1);

        if (user.empty())
            return "ERROR LOGIN requires a username\n";

        if (conn.logged_in)
            return "ERROR already logged in as " + conn.user + "\n";

        if (active_users.count(user))
            return "ERROR username already in use\n";

        conn.user = user;
        conn.logged_in = true;
        conn.role = 1;
        active_users.insert(user);

        return "OK\n";
    }

    if (op == "QUIT") {
        std::string extra;

        if (ss >> extra)
            return "ERROR QUIT takes no arguments\n";

        quit = true;
        return "OK\n";
    }

    // Market-data clients do not log in.
    if (op == "SUBSCRIBE" || op == "UNSUBSCRIBE") {
        if (conn.role == 1)
            return "ERROR " + op + " not permitted for trader clients\n";

        std::string stock, extra;

        if (!(ss >> stock))
            return "ERROR " + op + " requires an instrument\n";

        if (ss >> extra)
            return "ERROR " + op + " takes exactly one argument\n";

        if (stock != "JNST" && stock != "IMCT")
            return "ERROR unknown instrument " + stock + "\n";

        bool want = (op == "SUBSCRIBE");
        conn.role = 2;

        if (stock == "JNST")
            conn.sub_jnst = want;
        else
            conn.sub_imct = want;

        return "OK\n";
    }

    if (!conn.logged_in)
        return "ERROR not logged in\n";

    if (op == "BUY" || op == "SELL") {
        std::string stock, extra;
        long long qty_ll;
        long long price_ll;

        if (!(ss >> stock >> qty_ll >> price_ll)) {
            return "ERROR usage: " + op +
                   " <instrument> <quantity> <price>\n";
        }

        if (ss >> extra)
            return "ERROR " + op + " takes exactly three arguments\n";

        if (stock != "JNST" && stock != "IMCT")
            return "ERROR unknown instrument " + stock + "\n";

        // Protocol requires quantity and price to be in [1, 2147483647].
        if (qty_ll < 1 || qty_ll > 2147483647LL)
            return "ERROR quantity out of range\n";

        if (price_ll < 1 || price_ll > 2147483647LL)
            return "ERROR price out of range\n";

        int qty = static_cast<int>(qty_ll);
        int price = static_cast<int>(price_ll);

        return place_order(
            conn.connection_id,
            stock,
            op,
            qty,
            price,
            orders,
            connections
        );
    }

    if (op == "CANCEL") {
        long long id_ll;
        std::string extra;

        if (!(ss >> id_ll))
            return "ERROR CANCEL requires an order id\n";

        if (ss >> extra)
            return "ERROR CANCEL takes exactly one argument\n";

        // Order IDs are non-negative 32-bit integers.
        if (id_ll < 0 || id_ll > 2147483647LL)
            return "ERROR invalid order id\n";

        int id = static_cast<int>(id_ll);

        auto it = orders.find(id);

        if (it == orders.end())
            return "ERROR no such order\n";


        if (it->second.owner_connection_id != conn.connection_id)
            return "ERROR not your order\n";

        orders.erase(it);

        return "ORDER_CANCELLED " +
               std::to_string(id) + "\n";
    }

    return "ERROR unknown command " + op + "\n";
}

int main(int argc, char** argv) {
    const char* host = (argc > 1) ? argv[1] : "127.0.0.1";
    int port = (argc > 2) ? std::atoi(argv[2]) : 5000;

    bool verbose = true;

    for (int a = 3; a < argc; a++) {
        if (std::strcmp(argv[a], "-q") == 0)
            verbose = false;
    }

    if (port < 1 || port > 65535) {
        std::cerr << "Invalid port: " << port << std::endl;
        return 1;
    }

    int lfd = socket(AF_INET, SOCK_STREAM, 0);

    if (lfd < 0) {
        std::cout << "Error creating socket: "
                  << strerror(errno) << std::endl;
        return 1;
    }

    int on = 1;
    setsockopt(lfd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));

    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);

    if (inet_pton(AF_INET, host, &addr.sin_addr) != 1) {
        std::cerr << "Invalid IPv4 address: " << host << std::endl;
        close(lfd);
        return 1;
    }

    if (::bind(lfd, (sockaddr*)&addr, sizeof(addr)) < 0) {
        std::cout << "Error binding socket: "
                  << strerror(errno) << std::endl;
        close(lfd);
        return 1;
    }

    if (listen(lfd, 4096) < 0) {
        std::cout << "Error listening on socket: "
                  << strerror(errno) << std::endl;
        close(lfd);
        return 1;
    }

    int kq = kqueue();

    if (kq < 0) {
        std::cout << "Error creating kqueue: "
                  << strerror(errno) << std::endl;
        close(lfd);
        return 1;
    }

    struct kevent ev;

    EV_SET(
        &ev,
        lfd,
        EVFILT_READ,
        EV_ADD,
        0,
        0,
        nullptr
    );

    if (kevent(kq, &ev, 1, nullptr, 0, nullptr) < 0) {
        std::cout << "Error registering listening socket: "
                  << strerror(errno) << std::endl;
        close(kq);
        close(lfd);
        return 1;
    }

    std::map<int, Conn> connections;
    std::set<std::string> active_users;
    std::map<int, Order> orders;

    struct kevent events[64];

    auto drop_conn = [&](int fd) {
        auto it = connections.find(fd);

        if (it != connections.end()) {
            if (it->second.logged_in)
                active_users.erase(it->second.user);

            connections.erase(it);
        }

        EV_SET(&ev, fd, EVFILT_READ, EV_DELETE, 0, 0, nullptr);
        kevent(kq, &ev, 1, nullptr, 0, nullptr);

        close(fd);
    };

    std::cout << "listening on "
              << host << ":" << port << std::endl;

    for (;;) {
        int n = kevent(
            kq,
            nullptr,
            0,
            events,
            64,
            nullptr
        );

        if (n < 0) {
            if (errno == EINTR)
                continue;

            std::cout << "Error in kevent: "
                      << strerror(errno) << std::endl;
            break;
        }

        for (int i = 0; i < n; i++) {
            int fd = static_cast<int>(events[i].ident);

            if (fd == lfd) {
                int pending = static_cast<int>(events[i].data);
                if (pending < 1) pending = 1;

                for (int k = 0; k < pending; k++) {
                    int cfd = accept(lfd, nullptr, nullptr);

                    if (cfd < 0) {
                        if (errno != EAGAIN && errno != EWOULDBLOCK) {
                            std::cout << "accept: "
                                      << strerror(errno) << std::endl;
                        }
                        break;
                    }

                    int nosig = 1;
                    setsockopt(
                        cfd,
                        SOL_SOCKET,
                        SO_NOSIGPIPE,
                        &nosig,
                        sizeof(nosig)
                    );

                    EV_SET(
                        &ev,
                        cfd,
                        EVFILT_READ,
                        EV_ADD,
                        0,
                        0,
                        nullptr
                    );

                    if (kevent(kq, &ev, 1, nullptr, 0, nullptr) < 0) {
                        std::cout << "kevent add client: "
                                  << strerror(errno) << std::endl;
                        close(cfd);
                        continue;
                    }

                    connections[cfd] = Conn{
                        cfd,
                        next_connection_id++,
                        "",
                        "",
                        false,
                        false,
                        false
                    };

                    if (verbose) {
                        std::cout << "client connected: fd "
                                  << cfd
                                  << ", connection "
                                  << connections[cfd].connection_id
                                  << std::endl;
                    }
                }

                continue;
            }

            if ((events[i].flags & EV_EOF) && events[i].data == 0) {
                drop_conn(fd);
                continue;
            }

            auto conn_it = connections.find(fd);

            if (conn_it == connections.end())
                continue;

            Conn& c = conn_it->second;

            char buf[1024];

            ssize_t r = recv(
                fd,
                buf,
                sizeof(buf),
                0
            );

            if (r <= 0) {
                drop_conn(fd);
                continue;
            }

            c.acc.append(buf, static_cast<size_t>(r));

            size_t pos;

            while ((pos = c.acc.find('\n')) != std::string::npos) {
                std::string line =
                    c.acc.substr(0, pos);

                c.acc.erase(0, pos + 1);

                if (!line.empty() &&
                    line.back() == '\r') {
                    line.pop_back();
                }

                bool quit = false;

                std::string reply = parsing(
                    line,
                    c,
                    active_users,
                    quit,
                    orders,
                    connections
                );

                if (!send_all(fd, reply.data(), reply.size())) {
                    drop_conn(fd);
                    break;
                }

                if (quit) {
                    drop_conn(fd);
                    break;
                }
            }
        }
    }

    close(kq);
    close(lfd);

    return 0;
}
