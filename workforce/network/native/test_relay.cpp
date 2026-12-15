// Private, ephemeral TURN fixture for integration tests. Never accepts external traffic.
#include <juice/juice.h>
#include <iostream>
#include <string>

int main() {
    std::string password;
    if (!std::getline(std::cin,password) || password.size()<32) return 1;
    juice_server_credentials_t user{"test",password.c_str(),12};
    juice_server_config_t cfg{};
    cfg.bind_address="127.0.0.1";
    cfg.external_address="127.0.0.1";
    cfg.realm="maestro.local";
    cfg.credentials=&user;
    cfg.credentials_count=1;
    cfg.max_allocations=12;
    cfg.max_peers=8;
    auto server=juice_server_create(&cfg);
    if (!server) return 2;
    std::cout << juice_server_get_port(server) << std::endl;
    std::cin.get();
    juice_server_destroy(server);
}
