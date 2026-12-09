CXX      = c++
CXXFLAGS = -std=c++17 -O2 -Wall

all: exchange_server trader_client mdclient
	-@chmod +x server/run-server client/run-trader client/run-market-data experiment.py

exchange_server: src/server.cpp
	$(CXX) $(CXXFLAGS) -o exchange_server src/server.cpp

trader_client: src/client.cpp
	$(CXX) $(CXXFLAGS) -o trader_client src/client.cpp

mdclient: src/mdclient.cpp
	$(CXX) $(CXXFLAGS) -o mdclient src/mdclient.cpp

bonus: bonus_server conn_gen

bonus_server: bonus/server.cpp
	$(CXX) $(CXXFLAGS) -o bonus_server bonus/server.cpp

conn_gen: bonus/conn_gen.cpp
	$(CXX) $(CXXFLAGS) -o conn_gen bonus/conn_gen.cpp

clean:
	rm -f exchange_server trader_client mdclient bonus_server conn_gen

.PHONY: all bonus clean
