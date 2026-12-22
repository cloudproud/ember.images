"""Tests of the image IMAGE, built on the official image BASE of PostgreSQL MAJOR, with Docker (`make test`).

Each test runs `ember-receiver` (RUNTIME, the public runtime's conformance tools) as the platform: it writes a connection
key, accepts signed enrollment and sealed captures, stops when a capture shows MARKER in plain text, and lists what it
received. The server shares its network namespace, which has no other network, and gets the key's directory as
/run/secrets. The key is readable by root only, as a mounted secret often is.
"""

import base64
import os
import re
import subprocess
import tempfile
import time
import unittest
import uuid

IMAGE, BASE, RUNTIME = os.environ["IMAGE"], os.environ["BASE"], os.environ["RUNTIME"]
MARKER = "ember-secret-literal"
# Where the official image declares its volume.
DATA = "/var/lib/postgresql" if int(os.environ["MAJOR"]) >= 18 else "/var/lib/postgresql/data"
ADDRESS = "db.internal:5432"
CONFIGURED = {"EMBER_NODE": "shop-db", "EMBER_ADDRESSES": ADDRESS}

PROXY = """
import socket, ssl, sys, threading
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/tls/server.pem", "/tls/server.key")
def copy(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
listener = context.wrap_socket(socket.create_server(("127.0.0.1", 8443)), server_side=True)
while True:
    try: client, _ = listener.accept()
    except OSError: continue
    server = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
    for pair in ((client, server), (server, client)):
        threading.Thread(target=copy, args=pair, daemon=True).start()
"""


def docker(*args, check=True, **kwargs):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, **kwargs)
    if check and done.returncode:
        raise AssertionError(f"docker {' '.join(args)}: {done.stdout}{done.stderr}")
    return done


def until(condition, message, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if condition():
            return
        time.sleep(0.1)
    raise AssertionError(message() if callable(message) else message)


class Image(unittest.TestCase):
    def setUp(self):
        self.id = f"ember-test-{uuid.uuid4().hex[:12]}"
        self.server = f"{self.id}-server"
        self.platform = f"{self.id}-platform"
        self.secrets = self.volume("secrets")
        self.data = self.volume("data")
        self.addCleanup(docker, "rm", "-f", self.platform, check=False)
        docker("run", "-d", "--name", self.platform, "--network", "none", "-v", f"{self.secrets}:/work",
               "-v", f"{RUNTIME}:/runtime:ro", "--entrypoint", "/runtime/bin/ember-receiver", BASE,
               "/work/ember_key", "/work/results", MARKER)
        until(lambda: not docker("exec", self.platform, "test", "-f", "/work/ember_key", check=False).returncode,
              "the platform did not start")

    def volume(self, name):
        name = f"{self.id}-{name}"
        docker("volume", "create", name)
        self.addCleanup(docker, "volume", "rm", "-f", name, check=False)
        return name

    def start(self, *command, env=None, options=(), image=IMAGE):
        """Starts the server and waits until it serves TCP, which the server that runs setup scripts does not."""
        docker("rm", "-f", self.server, check=False)
        self.addCleanup(docker, "rm", "-f", self.server, check=False)
        env = {"POSTGRES_PASSWORD": "shop-secret", **(env or {})}
        docker("run", "-d", "--name", self.server, "--network", f"container:{self.platform}",
               "-v", f"{self.data}:{DATA}", "-v", f"{self.secrets}:/run/secrets:ro",
               *(arg for item in env.items() for arg in ("-e", "=".join(item))), *options, image, *command)
        until(lambda: not self.run_in("pg_isready", "-q", "-h", "127.0.0.1", check=False).returncode,
              lambda: "the server does not serve:\n" + self.logs())

    def run_in(self, *command, **kwargs):
        return docker("exec", self.server, *command, **kwargs)

    def sql(self, sql):
        return self.run_in("psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-Atc", sql).stdout.strip()

    def logs(self):
        done = docker("logs", self.server)
        return done.stdout + done.stderr

    def assert_logged(self, text):
        until(lambda: text in self.logs(), lambda: f"no {text!r} in the log:\n{self.logs()}")

    def results(self):
        return set(docker("exec", self.platform, "cat", "/work/results").stdout.splitlines())

    def assert_captured(self):
        self.sql(f"SELECT '{MARKER}'")
        want = {f"registration shop-db database_cluster {ADDRESS}", "event shop-db db", "event shop-db db_session",
                "database shop-db"}
        until(lambda: want <= self.results(), lambda: f"received {self.results()}, want {want}:\n{self.logs()}")
        self.assert_logged("ember: instance registered node=shop-db")

    def assert_without_ember(self, reason):
        self.assertEqual(self.sql("SHOW shared_preload_libraries"), "")
        self.assertIn(f"ember: {reason}", self.logs())
        self.assertIn("starting PostgreSQL without Ember", self.logs())

    def test_not_configured(self):
        self.start()
        self.assertEqual(self.sql("SHOW shared_preload_libraries"), "")
        self.assertNotIn("ember", self.logs())

    def test_new_database(self):
        with tempfile.NamedTemporaryFile("w", suffix=".sql") as setup:
            setup.write("CREATE TABLE setup AS SELECT current_setting('shared_preload_libraries') AS libraries;")
            setup.flush()
            os.chmod(setup.name, 0o644)
            self.start(env=CONFIGURED, options=("-v", f"{setup.name}:/docker-entrypoint-initdb.d/setup.sql:ro"))
        self.assertEqual(self.sql("SELECT libraries FROM setup"), "", "setup scripts ran with the sensor loaded")
        self.assertEqual(self.sql("SHOW shared_preload_libraries"), "ember")
        self.assert_captured()
        key = self.sql("SHOW ember.key_file")
        self.assertRegex(key, "^/dev/shm/")
        self.assertEqual(self.run_in("stat", "-c", "%a %U", key).stdout.strip(), "400 postgres")

    def test_existing_database(self):
        self.start(image=BASE)
        self.sql("CREATE TABLE kept AS SELECT 1 AS id")
        self.sql("ALTER SYSTEM SET shared_preload_libraries = 'pg_stat_statements'")
        docker("stop", self.server)
        self.start(env=CONFIGURED)
        self.assertEqual(self.sql("SHOW shared_preload_libraries"), "pg_stat_statements,ember")
        self.assertEqual(self.sql("SELECT id FROM kept"), "1")
        self.assert_captured()
        # An argument wins over ALTER SYSTEM, as in the official image.
        self.start("-c", "shared_preload_libraries=auto_explain, ember", env=CONFIGURED)
        self.assertEqual(self.sql("SHOW shared_preload_libraries"), "auto_explain, ember")
        # Turning Ember off again leaves nothing behind.
        self.start()
        self.assertEqual(self.sql("SHOW shared_preload_libraries"), "pg_stat_statements")

    def test_unprivileged_user(self):
        user = ("--user", "postgres")
        self.start(env=CONFIGURED, options=user)
        self.assert_without_ember("cannot read the connection key")
        docker("exec", self.platform, "chmod", "0444", "/work/ember_key")
        self.start(env=CONFIGURED, options=user)
        self.assertEqual(self.sql("SHOW ember.key_file"), "/run/secrets/ember_key")
        self.assert_captured()

    def test_incomplete_settings(self):
        for env, reason in (
            ({**CONFIGURED, "EMBER_KEY_FILE": "/run/secrets/missing"}, "cannot read the connection key"),
            ({**CONFIGURED, "EMBER_KEY_FILE": "/run/secrets"}, "cannot read the connection key"),
            ({**CONFIGURED, "EMBER_KEY_FILE": "ember_key"}, "EMBER_KEY_FILE is not an absolute path"),
            ({"EMBER_NODE": "shop-db"}, "EMBER_ADDRESSES is not set"),
            ({"EMBER_ADDRESSES": ADDRESS}, "EMBER_NODE is not set"),
        ):
            with self.subTest(env=env):
                self.start(env=env)
                self.assert_without_ember(reason)

    def test_invalid_settings_and_unreachable_platform(self):
        docker("exec", self.platform, "sh", "-c", f"echo emberkey1_{MARKER} > /work/invalid")
        for env, logged in (
            ({"EMBER_NODE": "not a name"}, "ember: cannot start standalone sender"),
            ({"EMBER_ADDRESSES": "'"}, "ember: cannot start standalone sender"),
            ({"EMBER_API_URL": "ftp://127.0.0.1"}, "ember: cannot start standalone sender"),
            ({"EMBER_KEY_FILE": "/run/secrets/invalid"}, "ember: cannot start the sender"),
            ({"EMBER_API_URL": "http://127.0.0.1:9"}, "tcp connect error: Connection refused"),
        ):
            with self.subTest(env=env):
                self.start(env={**CONFIGURED, **env})
                self.assert_logged(logged)
                self.assertEqual(self.sql("SELECT 1"), "1")
                self.assertNotIn(MARKER, self.logs())
        self.assertEqual(self.results(), set())

    def test_key_in_the_environment(self):
        self.start(env={"EMBER_KEY": MARKER})
        self.assertIn("ember: ignoring EMBER_KEY", self.logs())
        environ = docker("exec", "-u", "postgres", self.server, "cat", "/proc/1/environ").stdout
        self.assertIn("PGDATA=", environ)
        self.assertNotIn(MARKER, environ + self.logs())

    def test_https(self):
        """The sender trusts the system's roots: public ones, and a CA the operator adds."""
        self.assertIn("ISRG_Root_X1.pem", docker("run", "--rm", IMAGE, "ls", "/etc/ssl/certs").stdout)
        tls, proxy = self.volume("tls"), f"{self.id}-proxy"
        docker("run", "--rm", "-v", f"{tls}:/tls", "-w", "/tls", IMAGE, "bash", "-euc", """
            openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=ember-test -keyout ca.key -out ca.crt \\
                -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign
            openssl req -newkey rsa:2048 -nodes -subj /CN=localhost -keyout server.key -out server.csr
            printf 'subjectAltName=DNS:localhost\\nextendedKeyUsage=serverAuth\\n' > ext
            openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 1 -extfile ext -out server.pem
        """)
        key = docker("exec", self.platform, "cat", "/work/ember_key").stdout.strip().split("_", 1)[1]
        port = re.search(rb"http://127\.0\.0\.1:(\d+)", base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))).group(1)
        self.addCleanup(docker, "rm", "-f", proxy, check=False)
        docker("run", "-d", "--name", proxy, "--network", f"container:{self.platform}", "-v", f"{tls}:/tls:ro",
               "python:3-alpine", "python", "-c", PROXY, port.decode())
        env = {**CONFIGURED, "EMBER_API_URL": "https://localhost:8443"}
        self.start(env=env)
        self.assert_logged("invalid peer certificate: UnknownIssuer")
        self.assertEqual(self.results(), set(), "the sender accepted an unknown CA")
        trusting = f"{self.id}-trusting"
        self.addCleanup(docker, "rmi", "-f", trusting, check=False)
        ca = docker("run", "--rm", "-v", f"{tls}:/tls:ro", IMAGE, "cat", "/tls/ca.crt").stdout
        with tempfile.TemporaryDirectory() as context:
            with open(f"{context}/ca.crt", "w") as f:
                f.write(ca)
            with open(f"{context}/Dockerfile", "w") as f:
                f.write(f"FROM {IMAGE}\nCOPY ca.crt /usr/local/share/ca-certificates/\nRUN update-ca-certificates\n")
            docker("build", "-q", "-t", trusting, context)
        self.start(env=env, image=trusting)
        self.assert_captured()

    def test_commands_and_shutdown(self):
        self.assertIn("PostgreSQL", docker("run", "--rm", *("-e", "EMBER_NODE=shop-db"), IMAGE, "--version").stdout)
        self.assertEqual(docker("run", "--rm", IMAGE, "bash", "-c", "echo shell").stdout, "shell\n")
        self.start(env=CONFIGURED)
        self.assertEqual(self.run_in("cat", "/proc/1/comm").stdout, "postgres\n")
        docker("stop", self.server)
        self.assertEqual(docker("inspect", "-f", "{{.State.ExitCode}}", self.server).stdout.strip(), "0")
        self.assertIn("database system is shut down", self.logs())


if __name__ == "__main__":
    unittest.main(verbosity=2)
