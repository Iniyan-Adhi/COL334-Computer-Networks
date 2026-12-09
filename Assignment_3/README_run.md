Team Members:
Iniyan Adhithya G - 2024CS50050
Mukul Siloliya - 2022CS11629

Language and runtime: Python 3.10 on Ubuntu 22.04, standard library only.
No compilation, package installation, or Internet access is needed.

Run from the submission directory, on separate client and server machines:
  sudo ./server/run-server -p 8080 -d /path/to/document-root --log server.log
  sudo ./client/run-client http://10.10.3.10:8080/ -o page.html --log client.log

The launchers also work from other working directories when invoked by their
full paths. The server's default document root is ./www relative to the current
working directory; provide the directory and files to serve or use -d.

Run netcfg scripts as root with the existing lab interface names:
  sudo bash netcfg/client.sh IF_A IF_D
  sudo bash netcfg/r1.sh IF_A IF_B
  sudo bash netcfg/r2.sh IF_B IF_C IF_D
  sudo bash netcfg/server.sh IF_C

As specified, these scripts assume a fresh lab with strict rp_filter settings,
interfaces down and unaddressed, and no pre-existing lab/default routes.
SSH/NAT adapters are not configured by these scripts.
