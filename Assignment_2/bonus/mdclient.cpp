#include <sys/socket.h>
#include <sys/event.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <cerrno>
#include <cstring>
#include <cstdlib>
#include <string>
#include <sstream>
#include <iostream>

int main(int argc, char** argv) {
    const char* host = (argc > 1) ? argv[1] : "127.0.0.1";
    int         port = (argc > 2) ? atoi(argv[2]) : 5000;

    int sfd = socket(AF_INET, SOCK_STREAM, 0);
    if (sfd < 0) {
        std::cout << "Error creating socket: " << strerror(errno) << std::endl;
        return 1;
    }

    int on = 1;
    setsockopt(sfd, SOL_SOCKET, SO_NOSIGPIPE, &on, sizeof(on));

    sockaddr_in server_address{};
    server_address.sin_family = AF_INET;
    server_address.sin_port   = htons(port);
    inet_pton(AF_INET, host, &server_address.sin_addr);

    if (connect(sfd, (sockaddr*)&server_address, sizeof(server_address)) < 0) {
        std::cout << "Error connecting to server: " << strerror(errno) << std::endl;
        close(sfd);
        return 1;
    }

    int kq = kqueue();
    if (kq < 0) {
        std::cout << "Error creating kqueue: " << strerror(errno) << std::endl;
        close(sfd);
        return 1;
    }

    struct kevent ev[2];
    EV_SET(&ev[0], STDIN_FILENO, EVFILT_READ, EV_ADD, 0, 0, nullptr);
    EV_SET(&ev[1], sfd,          EVFILT_READ, EV_ADD, 0, 0, nullptr);
    if (kevent(kq, ev, 2, nullptr, 0, nullptr) < 0) {
        std::cout << "Error registering events: " << strerror(errno) << std::endl;
        close(sfd);
        close(kq);
        return 1;
    }

    std::cout << "Market-data client connected to " << host << ":" << port << "\n"
              << "Commands: SUBSCRIBE <instrument> | UNSUBSCRIBE <instrument> | QUIT"
              << std::endl;

    std::string in_acc;      // partial keyboard input, so whole commands can be checked
    std::string sock_acc;
    char buf[1024];
    bool running = true;
    struct kevent events[4];

    while (running) {
        int n = kevent(kq, nullptr, 0, events, 4, nullptr);
        if (n < 0) {
            if (errno == EINTR) continue;
            std::cout << "Error in kevent: " << strerror(errno) << std::endl;
            break;
        }

        for (int i = 0; i < n && running; i++) {
            int fd = (int)events[i].ident;

            if (fd == STDIN_FILENO) {
                ssize_t r = read(STDIN_FILENO, buf, sizeof(buf));
                if (r <= 0) { running = false; break; }
                in_acc.append(buf, r);

                size_t lpos;
                while ((lpos = in_acc.find('\n')) != std::string::npos) {
                    std::string line = in_acc.substr(0, lpos + 1);   // keep the newline
                    in_acc.erase(0, lpos + 1);

                    std::istringstream ls(line);
                    std::string verb;
                    ls >> verb;

                    // A market-data client is read-only with respect to trading,
                    // so refuse trading commands here instead of sending them.
                    if (verb == "LOGIN" || verb == "BUY" || verb == "SELL"
                        || verb == "CANCEL") {
                        std::cout << "ERROR " << verb
                                  << " is not available to a market-data client"
                                  << std::endl;
                        continue;
                    }
                    if (!verb.empty() && verb != "SUBSCRIBE"
                        && verb != "UNSUBSCRIBE" && verb != "QUIT") {
                        std::cout << "ERROR unknown command " << verb << std::endl;
                        continue;
                    }

                    if (send(sfd, line.data(), line.size(), 0) < 0) {
                        if (errno == EPIPE)
                            std::cout << "Server closed the connection." << std::endl;
                        else
                            std::cout << "Error sending data: " << strerror(errno) << std::endl;
                        running = false;
                        break;
                    }
                }
                continue;
            }

            if (fd == sfd) {
                ssize_t r = recv(sfd, buf, sizeof(buf), 0);
                if (r == 0) {
                    std::cout << "Server closed the connection." << std::endl;
                    running = false;
                    break;
                }
                if (r < 0) {
                    std::cout << "Error receiving data: " << strerror(errno) << std::endl;
                    running = false;
                    break;
                }

                sock_acc.append(buf, r);

                size_t pos;
                while ((pos = sock_acc.find('\n')) != std::string::npos) {
                    std::cout << sock_acc.substr(0, pos) << std::endl;
                    sock_acc.erase(0, pos + 1);
                }

                if (events[i].flags & EV_EOF) {
                    std::cout << "Server closed the connection." << std::endl;
                    running = false;
                }
            }
        }
    }

    close(kq);
    close(sfd);
    return 0;
}
