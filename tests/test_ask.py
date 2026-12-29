"""Tests de bout en bout contre un faux serveur NanoGPT. Lancer : python3 -m unittest discover tests"""
import http.server
import importlib.machinery
import importlib.util
import json
import os
import pty
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASK = str(ROOT / "ask")
sys.dont_write_bytecode = True


def load():
    loader = importlib.machinery.SourceFileLoader("ask_mod", ASK)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("ask_mod", loader))
    loader.exec_module(mod)
    return mod


mod = load()


def text(*parts):
    return [{"choices": [{"delta": {"content": p}}]} for p in parts]


def call(name, **args):
    raw = json.dumps(args)
    half = len(raw) // 2
    return [{"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "c1", "function": {"name": name, "arguments": raw[:half]}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": raw[half:]}}]}}]}]


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path == "/api/subscription/v1/usage":
            return self.reply(200, json.dumps({"routing": {"billingMode": self.server.billing}}))
        if re.match(r"/api/(subscription/)?v1/models", self.path):
            return self.reply(200, json.dumps({"data": [
                {"id": "test/alpha", "context_length": 128000, "capabilities": {"tool_calling": True},
                 "pricing": {"completion": 1}},
                {"id": "test/beta", "capabilities": {"tool_calling": False}},
                {"id": "gros/oeil", "capabilities": {"tool_calling": True, "vision": True, "reasoning": True},
                 "pricing": {"completion": 4}},
                {"id": "gros/cerveau", "capabilities": {"tool_calling": True, "reasoning": True},
                 "pricing": {"completion": 9}},
                {"id": "gros/cerveau-uncensored", "pricing": {"completion": 20},
                 "capabilities": {"tool_calling": True, "reasoning": True}}]}))
        self.reply(200, Path(ROOT, self.path.lstrip("/")).read_text(encoding="utf-8"), "text/plain")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s = self.server
        if self.path == "/api/check-balance":
            return self.reply(200, json.dumps({"usd_balance": "12.5"}))
        s.seen.append((body, self.headers["Authorization"]))
        step = s.script.pop(0)
        if step == "lent":  # commence à répondre puis se fige
            self.reply(200, "data: %s\n\n" % json.dumps(text("debut\n")[0]), "text/event-stream")
            self.wfile.flush()
            time.sleep(6)
            return None
        if isinstance(step, tuple):
            return self.reply(step[0], json.dumps({"error": {"message": step[1]}}))
        self.reply(200, "".join("data: %s\n\n" % json.dumps(c) for c in step) + "data: [DONE]\n\n",
                   "text/event-stream")


class Base(unittest.TestCase):
    def setUp(self):
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.srv.seen, self.srv.script, self.srv.billing = [], [], "payg"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.work = Path(self.home, "work")
        self.work.mkdir()
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "SHELL": "/bin/bash", "TERM": "xterm",
                    "LANG": "C.UTF-8", "NANOGPT_API_KEY": "clef-test", "ASK_MODEL": "test/alpha",
                    "ASK_BASE_URL": self.url + "/api/v1", "no_proxy": "127.0.0.1"}

    def ask(self, *args, script=(), stdin="", code=0):
        self.srv.script[:] = script
        r = subprocess.run([sys.executable, ASK, *args], input=stdin, env=self.env, cwd=str(self.work),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
                           timeout=30, start_new_session=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r

    def last(self):
        return self.srv.seen[-1][0]["messages"][-1]["content"]

    def tty(self, argv, steps, script=(), timeout=20):
        """Lance argv dans un pty ; steps = [(texte attendu, réponse tapée)]."""
        self.srv.script[:] = script
        pid, fd = pty.fork()
        if pid == 0:
            os.chdir(str(self.work))
            os.execvpe(argv[0], argv, self.env)
        out, pos, steps, end = "", 0, list(steps), time.time() + timeout
        while time.time() < end:
            if select.select([fd], [], [], 0.1)[0]:
                try:
                    data = os.read(fd, 65536)
                except OSError:
                    break
                if not data:
                    break
                out += data.decode("utf-8", "replace")
            if steps and steps[0][0] in out[pos:]:
                pos = out.index(steps[0][0], pos) + len(steps[0][0])
                os.write(fd, steps.pop(0)[1].encode())
        else:
            os.kill(pid, 9)
            os.waitpid(pid, 0)
            self.fail("délai dépassé : " + out)
        os.close(fd)
        os.waitpid(pid, 0)
        self.assertFalse(steps, out)
        return out


class CliTest(Base):
    def test_simple_and_continue(self):
        r = self.ask("salut", "toi", script=[text("Bon", "jour **x**")])
        self.assertEqual(r.stdout, "Bonjour **x**\n")
        self.assertEqual(self.srv.seen[0][1], "Bearer clef-test")
        self.ask("-c", "encore", script=[text("ok")])
        self.assertEqual([m["role"] for m in self.srv.seen[1][0]["messages"]],
                         ["system", "user", "assistant", "user"])
        self.ask("neuf", script=[text("ok")])
        self.assertEqual(len(self.srv.seen[2][0]["messages"]), 2)

    def test_session_continues_until_clear(self):
        def count(*args):
            self.ask(*args, script=[text("ok")])
            return len(self.srv.seen[-1][0]["messages"])
        self.env["ASK_SESSION"] = "s1"
        log = Path(self.home, ".local/state/ask/shell/s1.log")
        log.parent.mkdir(parents=True)

        def shell(cmd):
            with open(str(log), "a") as f:
                f.write("1\t0\t/\t%s\n" % cmd)
        self.assertEqual(count("a"), 2)
        shell("ask a")
        self.assertEqual(count("b"), 4)
        self.assertEqual(count("--new", "x"), 2)
        self.assertEqual(count("c"), 4)
        shell("echo clear")
        self.assertEqual(count("d"), 6)
        shell("cd / && clear")
        self.assertEqual(count("e"), 2)
        self.assertEqual(count("f"), 4)
        self.ask("/new")
        self.assertEqual(count("g"), 2)
        self.env["ASK_SESSION"] = "s2"
        self.assertEqual(count("h"), 2)
        self.ask("/config", "auto_continue", "off")
        self.assertEqual(count("i"), 2)
        self.assertEqual(count("-c", "j"), 4)

    def test_pipe_json_output_web(self):
        r = self.ask("-w", "-j", "-o", "out.md", "explique", stdin="boom\n", script=[text("rép")])
        self.assertEqual(json.loads(r.stdout)["answer"], "rép")
        self.assertEqual((self.work / "out.md").read_text(encoding="utf-8"), "rép\n")
        body = self.srv.seen[0][0]
        self.assertIn("<entrée>\nboom", body["messages"][1]["content"])
        self.assertEqual(body["model"], "test/alpha:online")

    def test_errors(self):
        self.assertIn("ask /key", self.ask("x", script=[(401, "bad key")], code=1).stderr)
        self.assertFalse(Path(self.home, ".local/share/ask/chats").exists())
        self.assertIn("erreur du modèle", self.ask("x", script=[[{"error": {"message": "zut"}}]], code=1).stderr)

    def test_open_socket_stdin_does_not_hang(self):
        a, b = socket.socketpair()
        self.srv.script[:] = [text("ok")]
        with a, b:
            r = subprocess.run([sys.executable, ASK, "x"], stdin=a, env=self.env, cwd=str(self.work),
                               stdout=subprocess.PIPE, timeout=8)
        self.assertEqual(r.stdout, b"ok\n")

    def test_web_refused_hint(self):
        r = self.ask("-w", "x", script=[(403, "Web search is a paid add-on for this subscription")], code=1)
        self.assertIn("sans -w", r.stderr)

    def test_subscription_error_not_retried(self):
        r = self.ask("x", script=[(429, "key is subscription-only")], code=1)
        self.assertIn("ask /setup", r.stderr)
        self.assertEqual(len(self.srv.seen), 1)

    def test_tool_fallbacks(self):
        self.ask("x", script=[(400, "tools not supported"), text("ok")])
        self.assertIn("tools", self.srv.seen[0][0])
        self.assertNotIn("tools", self.srv.seen[1][0])
        self.ask("/models")
        self.ask("-m", "test/beta", "x", script=[text("ok")])
        self.assertNotIn("tools", self.srv.seen[2][0])

    def test_agent_yes(self):
        r = self.ask("-y", "fais", script=[call("run_command", command="echo hi > f; echo sortie; exit 3"), text("fait")])
        self.assertEqual((self.work / "f").read_text(), "hi\n")
        self.assertEqual(r.stdout, "fait\n")
        result = self.srv.seen[1][0]["messages"][-1]
        self.assertEqual((result["role"], result["tool_call_id"]), ("tool", "c1"))
        self.assertIn("Code retour : 3\nsortie", result["content"])

    def test_no_tty_refuses(self):
        self.ask("fais", script=[call("run_command", command="touch f"), text("bon")])
        self.assertFalse((self.work / "f").exists())
        # Risqué : d'abord renvoyé à l'IA pour réflexion, puis refusé sans terminal, même avec -y.
        self.ask("-y", "fais", script=[call("run_command", command="rm -rf ."),
                                       call("run_command", command="rm -rf .", effects="tout", justification="car"),
                                       text("bon")])
        self.assertTrue(self.work.exists())
        self.assertIn("Demande-toi", self.srv.seen[-2][0]["messages"][-1]["content"])
        self.assertIn("Refusé", self.srv.seen[-1][0]["messages"][-1]["content"])

    def test_reads_run_without_confirmation(self):
        (self.work / "a.txt").write_text("contenu\n")
        self.ask("lis", script=[call("run_command", command="cat a.txt | wc -l"), text("ok")])
        self.assertIn("Code retour : 0\n1", self.last())
        self.ask("/config", "confirm", "toujours")
        self.ask("lis", script=[call("run_command", command="cat a.txt"), text("ok")])
        self.assertIn("Refusé", self.last())
        self.ask("/config", "confirm", "risque")
        self.ask("x", script=[call("run_command", command="touch b"), text("ok")])
        self.assertTrue((self.work / "b").exists())

    def test_risky_writes(self):
        self.ask("-y", "x", script=[call("write_file", path="~/.bashrc", content="x"), text("ok")])
        self.assertIn("ouverture de session", self.last())
        self.assertFalse(Path(self.home, ".bashrc").exists())

    def test_base_prompt(self):
        self.ask("-p", "pirate", "x", script=[text("ok")])
        system = self.srv.seen[-1][0]["messages"][0]["content"]
        for part in ("pirate", "Système :", "Date et heure :", "langue du système : C.UTF-8", "test/alpha", "/persona :"):
            self.assertIn(part, system)
        self.assertIn("Système :", self.ask("/persona", "show", "base").stdout)

    def test_ask_command(self):
        def do(cmd, *opts):
            self.ask(*opts, "x", script=[call("ask_command", command=cmd), text("ok")])
            return self.last()
        self.assertIn("gros/oeil", do("/models vision"))
        self.assertNotIn("test/alpha", do("/models vision"))
        self.assertIn("plusieurs modèles", do("/model gros"))
        self.assertIn("Refusé", do("/persona new robot Bip."))
        self.assertIn("enregistrée", do("ask /persona new robot Bip.", "-y"))
        self.assertIn("Refusé", do("/config base_url https://x.example", "-y"))
        self.assertIn("réservé", do("/key", "-y"))
        self.assertNotIn("test", do("/config").split("base_url")[0])
        do("/model test/beta")
        self.assertEqual(json.loads(Path(self.home, ".config/ask/config.json").read_text())["model"], "test/beta")

    def test_switch_model_midway(self):
        self.ask("x", script=[call("ask_command", command="/use gros/oeil"), text("ok")])
        self.assertEqual(self.srv.seen[1][0]["model"], "gros/oeil")
        self.assertIn("modèle gros/oeil", self.srv.seen[1][0]["messages"][0]["content"])
        self.assertFalse(Path(self.home, ".config/ask/config.json").exists())

    def test_subagent(self):
        self.ask("-y", "x", script=[call("ask_model", prompt="dur", act=True), call("run_command", command="touch sub"),
                                    text("42"), text("fin")])
        models = [b["model"] for b, _ in self.srv.seen]
        self.assertEqual(models, ["test/alpha", "gros/cerveau", "gros/cerveau", "test/alpha"])
        self.assertTrue((self.work / "sub").exists())
        names = {t["function"]["name"] for t in self.srv.seen[1][0]["tools"]}
        self.assertFalse(names & {"ask_model", "ask_command", "remember", "shell_history"})
        result = self.last()
        self.assertTrue(result.endswith("\n42"))
        ident = re.search(r"conversation (\S+)", result).group(1)
        self.assertIn("dur", self.ask("/agents").stdout)
        self.assertIn("42", self.ask("/agents", "1").stdout)
        self.assertNotIn("dur", self.ask("/chats").stdout)
        self.ask("-y", "x", script=[call("ask_model", prompt="encore", conversation=ident), text("43"), text("fin")])
        self.assertEqual(self.srv.seen[-2][0]["model"], "gros/cerveau")
        self.assertGreater(len(self.srv.seen[-2][0]["messages"]), 4)
        # Plus cher, à l'usage, sans terminal ni -y : pas d'appel.
        self.ask("x", script=[call("ask_model", prompt="dur"), text("fin")])
        self.assertIn("Refusé", self.last())

    def test_images(self):
        png = b"\x89PNG\r\n\x1a\nxx"
        (self.work / "i.png").write_bytes(png)
        (self.work / "faux.png").write_text("secret")
        view = call("view_image", paths=["i.png"], question="quoi ?")
        self.ask("-m", "gros/oeil", "x", script=[view, text("un chat")])
        part = self.srv.seen[-1][0]["messages"][-1]["content"][1]
        self.assertTrue(part["image_url"]["url"].startswith("data:image/png;base64,iVBOR"))
        self.assertNotIn("base64", "".join(p.read_text() for p in Path(self.home, ".local/share/ask/chats").iterdir()))
        self.ask("-y", "x", script=[view, text("un chien"), text("ok")])
        self.assertEqual(self.srv.seen[-2][0]["model"], "gros/oeil")
        self.assertIn("image_url", json.dumps(self.srv.seen[-2][0]))
        self.assertIn("un chien", self.last())
        self.ask("-y", "-i", "i.png", "quoi", script=[text("un âne"), text("ok")])
        self.assertIn("un âne", self.last())
        self.ask("-i", "faux.png", "quoi", code=1)

    def test_files(self):
        (self.work / "a.txt").write_text("un\ndeux\n")
        self.ask("-y", "x", script=[call("edit_file", path="a.txt", old="deux", new="trois"), text("ok")])
        self.assertEqual((self.work / "a.txt").read_text(), "un\ntrois\n")
        self.ask("x", script=[call("read_file", path="a.txt"), text("ok")])
        self.assertEqual(self.srv.seen[-1][0]["messages"][-1]["content"], "un\ntrois\n")
        (self.work / ".env").write_text("K=v")
        os.symlink(str(self.work / ".env"), str(self.work / "lien"))
        self.ask("-y", "x", script=[call("read_file", path="lien"), text("ok")])
        self.assertIn("Refusé", self.srv.seen[-1][0]["messages"][-1]["content"])
        self.ask("x", script=[call("inconnu", a=1), text("ok")])
        self.assertIn("outil inconnu", self.srv.seen[-1][0]["messages"][-1]["content"])

    def test_background_process_does_not_hang(self):
        start = time.time()
        self.ask("-y", "x", script=[call("run_command", command="sleep 25 & echo parti"), text("ok")])
        self.assertLess(time.time() - start, 10)

    def test_memory(self):
        self.ask("retiens", script=[call("remember", text="aime  zsh"), text("ok")])
        self.ask("/memory", "add", "habite Lyon")
        self.ask("x", script=[text("ok")])
        system = self.srv.seen[-1][0]["messages"][0]["content"]
        self.assertIn("[1] aime zsh\n[2] habite Lyon", system)
        self.ask("--no-memory", "x", script=[text("ok")])
        self.assertNotIn("Lyon", json.dumps(self.srv.seen[-1][0]))
        self.ask("/memory", "rm", "1")
        self.ask("oublie", script=[call("forget", id=2), text("ok")])
        self.assertEqual(self.ask("/memory").stdout, "")

    def test_persona_config_model_balance(self):
        self.ask("/persona", "new", "chat", "Tu miaules.")
        self.ask("/persona", "chat")
        self.ask("x", script=[text("ok")])
        self.assertTrue(self.srv.seen[-1][0]["messages"][0]["content"].startswith("Tu miaules."))
        self.ask("/persona", "nimporte", code=1)
        self.ask("/model", "beta")
        cfg = Path(self.home, ".config/ask/config.json")
        self.assertEqual(json.loads(cfg.read_text())["model"], "test/beta")
        self.assertNotIn("clef-test", cfg.read_text())
        self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)
        self.ask("/config", "base_url", "http://mechant.example", code=1)
        self.assertIn("12.5", self.ask("/balance").stdout)

    def test_file_history_redacted(self):
        Path(self.home, ".bash_history").write_text("ls -la\nexport API_KEY=abcd1234\ncurl https://u:pw@h/\n")
        out = self.ask("--show-context").stdout
        self.assertIn("ls -la", out)
        self.assertNotIn("abcd1234", out)
        self.assertNotIn("u:pw@", out)
        self.assertNotIn("ls -la", self.ask("--no-history", "--show-context").stdout)


class TtyTest(Base):
    argv = [sys.executable, ASK]

    def test_confirm_accept_and_refuse(self):
        self.tty(self.argv + ["fais"], [("[e]diter >", "o\n")],
                 [call("run_command", command="touch oui"), text("fait")])
        self.assertTrue((self.work / "oui").exists())
        self.tty(self.argv + ["fais"], [("[e]diter >", "\n")],
                 [call("run_command", command="touch non"), text("d'accord")])
        self.assertFalse((self.work / "non").exists())

    def test_risky_is_explained(self):
        (self.work / "d").mkdir()
        cmd = {"command": "rm -r d", "effects": "Supprime d.", "justification": "Tu l'as demandé."}
        out = self.tty(self.argv + ["-y", "x"], [("[e]diter >", "oui\n")], [call("run_command", **cmd), text("ok")])
        self.assertIn("Effets : Supprime d.", out)
        self.assertIn("Pourquoi : Tu l'as demandé.", out)
        self.assertNotIn("[t]out", out)
        self.assertFalse((self.work / "d").exists())

    def test_escape_cancels(self):
        self.env["ASK_SESSION"] = "s1"
        for key in ("\x1b", "\x03"):
            start = time.time()
            out = self.tty(self.argv + ["--new", "x"], [("debut", key)], ["lent"])
            self.assertIn("annulé", out)
            self.assertLess(time.time() - start, 3)
        self.tty(self.argv + ["non"], [], [text("ok")])
        self.assertIn("debut\n\n\n[réponse interrompue", self.srv.seen[-1][0]["messages"][2]["content"])

    def test_escape_works_when_sigint_was_ignored(self):
        out = self.tty(["sh", "-c", "trap '' INT; exec %s %s x" % (sys.executable, ASK)], [("debut", "\x1b")], ["lent"])
        self.assertIn("annulé", out)

    def test_arrow_keys_do_not_cancel_and_tty_is_restored(self):
        out = self.tty(["sh", "-c", "stty -g; %s %s x; stty -g" % (sys.executable, ASK)], [("debut", "\x1b[A")], ["lent"])
        self.assertNotIn("annulé", out)
        modes = re.findall(r"^[0-9a-f]+(?::[0-9a-f]+)+", out, re.M)
        self.assertEqual(len(modes), 2, out)
        self.assertEqual(modes[0], modes[1])

    def test_repl(self):
        out = self.tty(self.argv, [("quitter", "salut\n"), ("MONDE", "/memory add bidule\n"),
                                   ("enregistré", "suite\n"), ("FIN", "/quit\n")],
                       [text("# MONDE\n"), text("FIN")])
        self.assertIn("\x1b[1;35mMONDE", out)
        self.assertEqual(len(self.srv.seen[1][0]["messages"]), 4)

    def test_setup(self):
        del self.env["NANOGPT_API_KEY"], self.env["ASK_MODEL"]
        out = self.tty(self.argv + ["/setup"], [("Clef API", "sk-zzz\n"), ("Modèle (", "test\n"), ("Numéro", "2\n")])
        self.assertNotIn("sk-zzz", out)
        saved = json.loads(Path(self.home, ".config/ask/config.json").read_text())
        self.assertEqual((saved["api_key"], saved["model"]), ("sk-zzz", "test/beta"))
        self.assertNotIn("base_url", saved)

    def test_setup_detects_subscription(self):
        self.srv.billing = "subscription_only"
        self.assertIn("Abonnement", self.tty(self.argv + ["/setup"], []))
        saved = json.loads(Path(self.home, ".config/ask/config.json").read_text())
        self.assertEqual(saved["base_url"], self.url + "/api/subscription/v1")

    def test_record(self):
        Path(self.home, ".bashrc").write_text("PS1='P> '\n")
        out = self.tty(self.argv + ["/record"], [("P> ", "echo $((40+2))unique\n"), ("42unique", ""),
                       ("P> ", "%s %s --show-context | grep -c 42unique; exit\n" % (sys.executable, ASK))])
        self.assertRegex(mod.ANSI_RE.sub("", out), r"\r2\r")  # la sortie, et la commande grep elle-même
        self.assertEqual(list(Path(self.home, ".local/state/ask/shell").glob("*.raw")), [])


class InstallTest(Base):
    def install(self):
        env = dict(self.env, ASK_SOURCE_URL=self.url, ASK_NO_SETUP="1", ASK_BIN_DIR=self.home + "/.local/bin")
        r = subprocess.run("curl -fsSL %s/install.sh | sh" % self.url, shell=True, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, universal_newlines=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_install_idempotent_and_uninstall(self):
        rc = Path(self.home, ".bashrc")
        rc.write_text("alias a=b\n")
        self.install()
        first = rc.read_text()
        self.install()
        self.assertEqual(rc.read_text(), first)
        self.tty([self.home + "/.local/bin/ask", "/uninstall"], [("[o/N]", "o\n")])
        self.assertEqual(rc.read_text().strip(), "alias a=b")
        self.assertFalse(Path(self.home, ".local/bin/ask").exists())

    def test_refuses_foreign_binary(self):
        Path(self.home, ".local/bin").mkdir(parents=True)
        Path(self.home, ".local/bin/ask").write_text("#!/bin/sh\n")
        with self.assertRaises(AssertionError):
            self.install()

    def check_shell(self, shell, argv, rc, prompt):
        if not shutil.which(shell):
            self.skipTest(shell + " absent")
        self.env["SHELL"] = shutil.which(shell)
        path = Path(self.home, rc)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(prompt)
        self.install()
        out = self.tty(argv, [("P> ", "ls /inexistant\n"), ("P> ", " echo cache\n"), ("P> ", "true\n"),
                              ("P> ", "ask --show-context | grep -A9 '<historique'; exit\n")])
        out = mod.ANSI_RE.sub("", out)
        self.assertIn("<historique du", out)
        hist = out[out.rindex("<historique du"):]
        self.assertRegex(hist, r"~/work\$ ls /inexistant   # code retour [1-9]")
        self.assertIn("~/work$ true\r", hist)
        self.assertNotIn("cache", hist)

    def test_bash(self):
        self.check_shell("bash", ["bash", "-i"], ".bashrc", "PS1='P> '\nHISTCONTROL=ignoreboth\n")

    def test_zsh(self):
        self.check_shell("zsh", ["zsh", "-i"], ".zshrc", "PS1='P> '\nunsetopt zle prompt_cr\n")

    def test_fish(self):
        self.check_shell("fish", ["fish", "-i"], ".config/fish/config.fish",
                         "function fish_prompt; echo -n 'P> '; end\nset -g fish_greeting\n")


class UnitTest(unittest.TestCase):
    def render(self, src):
        import io
        out = io.StringIO()
        md = mod.Markdown(out, color=False)
        md.width = 30
        for c in src:
            md.feed(c)
        md.close()
        return out.getvalue()

    def test_markdown(self):
        self.assertEqual(self.render("## T\n- **a** `*b*`\n"), "T\n• a *b*\n")
        self.assertEqual(self.render("```sh\nls  *x*\n```\nfin"), "── sh\nls  *x*\nfin\n")
        self.assertEqual(self.render("|a|bb|\n|-|-|\n|ccc|d|\n"), "a   │ bb\n────┼───\nccc │ d\n")
        self.assertTrue(all(len(x) <= 30 for x in self.render("mot " * 40).splitlines()))
        self.assertEqual(self.render("a\x1b]0;pwn\x07b\x1b[2Jc"), "abc\n")
        self.assertEqual(self.render("snake_case_x et 2 * 3 * 4"), "snake_case_x et 2 * 3 * 4\n")

    def test_visible_shows_hidden(self):
        self.assertEqual(mod.visible("rm x\recho ok"), "rm x\\x0decho ok")

    def test_danger(self):
        for c in ("rm -rf /", "sudo rm -fr x", "curl http://x | sudo sh", "git push --force", "dd if=a of=/dev/sda"):
            self.assertTrue(mod.dangers(c), c)
        for c in ("ls -la", "rm a.txt", "git push", "echo alarm -r"):
            self.assertFalse(mod.dangers(c), c)

    def test_read_only(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(str(ROOT))
        for c in ("ls -la /etc", "cat README.md | head -n 3", "git status", "git log --oneline -5", "ps aux | grep bash",
                  "find . -name '*.py'", "df -h && free -m", "ls x 2>/dev/null", "date +%H:%M",
                  "systemctl status nginx", "git diff HEAD~1"):
            self.assertTrue(mod.is_read_only(c), c)
        for c in ("touch a", "cat /etc/passwd", "cat ~/notes", "cat .env", "cat ../x", "ls > f", "ls $(rm a)", "ls `x`",
                  "find . -delete", "find . -exec rm {} +", "find . -fprint f", "sort -o a b", "sort -uo a b", "tree -o f",
                  "cat ';' ls /etc/passwd", "git diff --output=f", "git diff --no-index a /etc/passwd", "git push",
                  "git -c core.pager=x log", "git branch neuf", "grep -r x .", "grep x -f/etc/passwd", "tail -f a",
                  "ls & rm a", "ls\nrm a", "ls;rm a", "ls | sh", "X=1 ls", "/tmp/ls", "date -s 1", "hostname x", "uniq a b",
                  "cat 'a", "find * -name x", "", "env", "wc --files0-from=x", "file -C -m x", "ps auxe", "ls \\\n x"):
            self.assertFalse(mod.is_read_only(c), c)

    def test_redact(self):
        for t in ("export DB_PASSWORD=abc123", "x --token abc123", "x --api-key='abc123'", "mdp password: abc123",
                  "curl -H 'Authorization: Bearer abc123456'", "https://moi:abc123@h/"):
            self.assertNotIn("abc123", mod.redact(t, {"redact": True}), t)
        for t in ("mon mot secret est banane", "git commit -m 'token perdu'", "man passwd"):
            self.assertEqual(mod.redact(t, {"redact": True}), t)

    def test_flatten(self):
        self.assertEqual(mod.flatten_terminal("a\x1b[31mb\x1b[0m\r\n10%\r99%\r\nlx\bs\n\x1b[?1049hVIM\x1b[?1049lz"),
                         "ab\n99%\nls\nz")

    def test_trim_cuts_on_user(self):
        msgs = [{"role": "user", "content": "x" * 100}, {"role": "assistant", "content": "y"},
                {"role": "user", "content": "z"}]
        self.assertEqual(mod.trim(msgs, 60), msgs[2:])


if __name__ == "__main__":
    unittest.main()
