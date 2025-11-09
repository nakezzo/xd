#!/usr/bin/env python3
"""
proxy_smtp_validator.py

Read emails from emails.txt (one per line), validate basic format + MX,
then attempt an SMTP connection to MX host to check reachability.

Supports using a proxy:
  - SOCKS5:  socks5://user:pass@IP:PORT  or socks5://IP:PORT  or IP:PORT (defaults to socks5)
  - HTTP CONNECT: http://user:pass@IP:PORT

Outputs results.csv with columns:
 email,status,reason,mx,used_proxy,remote_ip

Dependencies:
 pip install requests pysocks dnspython
"""
import os
import re
import ssl
import socket
import base64
import argparse
import csv
import time

import dns.resolver
import requests
import socks   # PySocks

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

TIMEOUT = 12  # seconds for network ops

# ---------------------------
# Proxy parsing helpers
# ---------------------------
def parse_proxy_str(s):
    """
    Parse proxy string formats:
      socks5://user:pass@host:port
      http://user:pass@host:port
      host:port   (treated as socks5)
    Returns dict: {type:'socks5'/'http', host, port, user, passwd}
    """
    if not s:
        return None
    s = s.strip()
    proto = None
    user = None
    passwd = None
    if "://" in s:
        proto, rest = s.split("://", 1)
    else:
        # assume socks5
        proto = "socks5"
        rest = s
    if "@" in rest:
        auth, hostport = rest.split("@", 1)
        if ":" in auth:
            user, passwd = auth.split(":", 1)
        else:
            user = auth
            passwd = None
    else:
        hostport = rest
    if ":" not in hostport:
        raise ValueError("Invalid proxy host:port in: " + s)
    host, port = hostport.rsplit(":", 1)
    return {"type": proto.lower(), "host": host, "port": int(port), "user": user, "passwd": passwd}

# ---------------------------
# Context managers for proxying sockets
# ---------------------------
class Socks5SocketPatch:
    """
    Context manager that temporarily replaces socket.socket with socks.socksocket
    and sets default socks proxy (SOCKS5).
    """
    def __init__(self, host, port, user=None, passwd=None):
        self.host = host
        self.port = port
        self.user = user
        self.passwd = passwd
        self.orig_socket = socket.socket

    def __enter__(self):
        if self.user:
            socks.set_default_proxy(socks.SOCKS5, self.host, self.port, username=self.user, password=self.passwd)
        else:
            socks.set_default_proxy(socks.SOCKS5, self.host, self.port)
        socket.socket = socks.socksocket
        return self

    def __exit__(self, exc_type, exc, tb):
        socket.socket = self.orig_socket
        socks.set_default_proxy()  # reset

class HttpConnectPatch:
    """
    Context manager which overrides socket.create_connection to tunnel via an HTTP proxy using CONNECT.
    This allows libraries that call socket.create_connection (like smtplib) to go through an HTTP proxy.
    """
    def __init__(self, proxy_host, proxy_port, proxy_user=None, proxy_pass=None, timeout=TIMEOUT):
        self.proxy_host = proxy_host
        self.proxy_port = proxy_port
        self.proxy_user = proxy_user
        self.proxy_pass = proxy_pass
        self.timeout = timeout
        self.orig_create_conn = socket.create_connection

    def _create_conn_via_proxy(self, address, timeout=None, source_address=None):
        """
        address: (host, port) target we want to reach via proxy
        returns: connected socket to the target (tunneled)
        """
        target_host, target_port = address
        # 1) connect to proxy
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout or self.timeout)
        sock.connect((self.proxy_host, self.proxy_port))
        # 2) send CONNECT request
        connect_str = "CONNECT {}:{} HTTP/1.1\r\nHost: {}:{}\r\n".format(target_host, target_port, target_host, target_port)
        if self.proxy_user:
            auth = "{}:{}".format(self.proxy_user, self.proxy_pass or "")
            auth_b64 = base64.b64encode(auth.encode()).decode()
            connect_str += "Proxy-Authorization: Basic {}\r\n".format(auth_b64)
        connect_str += "\r\n"
        sock.sendall(connect_str.encode())
        # 3) read response (simple)
        resp = b""
        sock.settimeout(3)
        while b"\r\n\r\n" not in resp:
            chunk = sock.recv(4096)
            if not chunk:
                break
            resp += chunk
            if len(resp) > 65536:
                break
        # parse status
        try:
            header = resp.split(b"\r\n", 1)[0].decode(errors="ignore")
            parts = header.split(" ", 2)
            if len(parts) < 2:
                raise RuntimeError("Bad proxy response")
            status = int(parts[1])
        except Exception as e:
            sock.close()
            raise RuntimeError("Bad CONNECT response from proxy: {}".format(e))
        if status != 200:
            sock.close()
            raise RuntimeError("Proxy CONNECT failed with status {}".format(status))
        # 4) If target is SSL/SMTPS (port 465) we will wrap later; for STARTTLS we do plain then upgrade.
        return sock

    def __enter__(self):
        # patch create_connection
        def wrapper(address, timeout=None, source_address=None):
            return self._create_conn_via_proxy(address, timeout=timeout or self.timeout, source_address=source_address)
        socket.create_connection = wrapper
        return self

    def __exit__(self, exc_type, exc, tb):
        socket.create_connection = self.orig_create_conn

# ---------------------------
# SMTP test helpers
# ---------------------------
import smtplib

def smtp_probe(mx_host, mx_port=25, timeout=10, use_tls=False):
    """
    Attempts to connect and read the server banner.
    Returns (True/False, remote_ip, banner or error)
    """
    try:
        # create raw socket connection to the host:port (smtplib will do it too)
        s = socket.create_connection((mx_host, mx_port), timeout=timeout)
        remote_ip = s.getpeername()[0]
        # read initial banner line
        f = s.makefile("rb", buffering=0)
        banner = f.readline().decode(errors="ignore").strip()
        s.close()
        return True, remote_ip, banner
    except Exception as e:
        return False, None, str(e)

def smtp_probe_with_smtplib(mx_host, mx_port=25, timeout=10, helo_host="example.com"):
    """
    Use smtplib.SMTP to perform a polite connection and EHLO.
    Returns (ok_bool, remote_ip, message)
    """
    try:
        smtp = smtplib.SMTP(timeout=timeout)
        smtp.set_debuglevel(0)
        code, msg = smtp.connect(mx_host, mx_port)
        if code and code >= 400:
            smtp.close()
            return False, None, f"connect failed {code} {msg}"
        # try EHLO
        try:
            smtp.ehlo_or_helo_if_needed()
        except Exception:
            pass
        remote = smtp.sock.getpeername()[0] if smtp.sock else None
        smtp.quit()
        return True, remote, f"{code} {msg}"
    except Exception as e:
        return False, None, str(e)

# ---------------------------
# MX lookup
# ---------------------------
def get_mx_records(domain):
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=10.0)
        # sort by preference
        mxs = sorted([(r.preference, str(r.exchange).rstrip(".")) for r in answers], key=lambda x: x[0])
        return [m[1] for m in mxs]
    except Exception:
        return []

# ---------------------------
# Main validator
# ---------------------------
def check_email(email, proxy=None):
    """
    Returns dict with keys:
      email, status ('valid'/'invalid'/'unknown'), reason, mx, used_proxy, remote_ip
    """
    email = email.strip()
    out = {"email": email, "status": "unknown", "reason": "", "mx": "", "used_proxy": "", "remote_ip": ""}
    if not EMAIL_RE.match(email):
        out["status"] = "invalid"
        out["reason"] = "bad_format"
        return out
    local, domain = email.rsplit("@", 1)
    mxs = get_mx_records(domain)
    if not mxs:
        out["status"] = "invalid"
        out["reason"] = "no_mx"
        return out
    out["mx"] = ",".join(mxs)
    # prepare proxy usage
    if proxy:
        p = proxy
        ptype = p.get("type")
        host = p.get("host")
        port = p.get("port")
        user = p.get("user")
        passwd = p.get("passwd")
        out["used_proxy"] = "{}://{}:{}".format(ptype, host, port)
    else:
        p = None
        ptype = None
    # try each MX
    for mx in mxs:
        # try ports: 25 then 587 then 465 (for smtps)
        for port in (25, 587, 465):
            # for each combination try: with proxy (if provided) or direct
            try:
                if p:
                    if ptype.startswith("socks"):
                        # use SOCKS5 via patch
                        with Socks5SocketPatch(host, port=p["port"], user=p["user"], passwd=p["passwd"]):
                            ok, rip, msg = smtp_probe_with_smtplib(mx, port, timeout=TIMEOUT)
                            if ok:
                                out["status"] = "valid"
                                out["reason"] = "smtp_ok"
                                out["remote_ip"] = rip
                                return out
                            else:
                                # continue to next port/mx
                                pass
                    elif ptype.startswith("http"):
                        # use HTTP CONNECT patch (tunnel)
                        with HttpConnectPatch(p["host"], p["port"], p["user"], p["passwd"], timeout=TIMEOUT):
                            ok, rip, msg = smtp_probe_with_smtplib(mx, port, timeout=TIMEOUT)
                            if ok:
                                out["status"] = "valid"
                                out["reason"] = "smtp_ok"
                                out["remote_ip"] = rip
                                return out
                            else:
                                pass
                    else:
                        # unknown proxy type: try direct failover
                        pass
                else:
                    # no proxy: direct
                    ok, rip, msg = smtp_probe_with_smtplib(mx, port, timeout=TIMEOUT)
                    if ok:
                        out["status"] = "valid"
                        out["reason"] = "smtp_ok"
                        out["remote_ip"] = rip
                        return out
            except Exception as ex:
                # record last error and continue trying other ports/mx
                out["reason"] = f"error:{ex}"
                continue
    # if we reach here — not validated via SMTP
    if out["status"] != "valid":
        out["status"] = "unknown"
        if out["reason"] == "":
            out["reason"] = "no_smtp_response"
    return out

# ---------------------------
# CLI / Runner
# ---------------------------
def main():
    parser = argparse.ArgumentParser(description="Email SMTP validator with proxy support")
    parser.add_argument("--proxy", help="proxy string e.g. socks5://user:pass@host:port or http://host:port")
    parser.add_argument("--input", default="emails.txt", help="input file (one email per line)")
    parser.add_argument("--output", default="results.csv", help="output CSV")
    args = parser.parse_args()

    proxy_arg = args.proxy or os.environ.get("MY_PROXY")
    proxy = None
    if proxy_arg:
        try:
            proxy = parse_proxy_str(proxy_arg)
        except Exception as e:
            print("Bad proxy string:", e)
            return

    if not os.path.exists(args.input):
        print("Input file not found:", args.input)
        return

    emails = []
    with open(args.input, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                emails.append(line)

    results = []
    for i, em in enumerate(emails, start=1):
        print(f"[{i}/{len(emails)}] Checking {em} ...", flush=True)
        try:
            r = check_email(em, proxy=proxy)
        except Exception as ex:
            r = {"email": em, "status": "unknown", "reason": f"exception:{ex}", "mx":"", "used_proxy": proxy_arg or "", "remote_ip": ""}
        results.append(r)
        # small delay to be polite
        time.sleep(0.8)

    # write CSV
    with open(args.output, "w", newline="", encoding="utf-8") as csvf:
        writer = csv.DictWriter(csvf, fieldnames=["email","status","reason","mx","used_proxy","remote_ip"])
        writer.writeheader()
        for row in results:
            writer.writerow(row)

    print("Done. Results written to", args.output)

if __name__ == "__main__":
    main()
