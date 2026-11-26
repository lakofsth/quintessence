#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Behavioural equivalence of tools/topology_scan.py's per-file body read before and after 4bda335.
Usage: topology-read-equivalence.py <repo> <rev-before> <rev-after>
Lifts the `try:` statement that reads `path` into `txt` out of main()'s per-file loop at each
revision (git show, AST), runs it as a function over a fixture tree in a child `python -X dev`,
and compares the text read per file and the ResourceWarnings raised. The rest of main() is not
run: it builds a SearchIndex, which embeds (a model call this estate's suites may not make)."""
import ast, json, os, subprocess, sys, tempfile
repo, before, after = sys.argv[1:4]
def lift(rev):
    src = subprocess.run(["git", "-C", repo, "show", f"{rev}:tools/topology_scan.py"], capture_output=True, text=True, check=True).stdout
    main = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "main")
    loop = next(n for n in ast.walk(main) if isinstance(n, ast.For) and ast.unparse(n.target).strip("()") == "key, path")
    tr = next(n for n in loop.body if isinstance(n, ast.Try))
    return "def read(path):\n" + "\n".join("    " + l for l in ast.unparse(tr).splitlines()) + "\n    return txt\n"
fx = tempfile.mkdtemp(prefix="topo-fx-")
def w(name, data): p = os.path.join(fx, name); open(p, "wb").write(data); return p
files = {
 "utf8": w("a.md", "# head\n- 2026-11-01T00:00:00Z update [[b]]\n".encode()),
 "latin1-bytes": w("b.md", b"caf\xe9 [[a]]\n\xff\xfe"),
 "empty": w("c.md", b""),
 "crlf": w("d.md", b"x\r\ny\r\n"),
}
os.mkdir(os.path.join(fx, "dir.md")); files["directory"] = os.path.join(fx, "dir.md")
u = w("u.md", b"secret"); os.chmod(u, 0); files["unreadable"] = u
os.symlink(os.path.join(fx, "nope"), os.path.join(fx, "dangling.md")); files["dangling"] = os.path.join(fx, "dangling.md")
child = r'''
import sys, json, warnings, gc
exec(sys.stdin.read())
files = json.loads(sys.argv[1]); out = {}; rw = []
with warnings.catch_warnings(record=True) as ws:
    warnings.simplefilter("always")
    for k, p in files.items():
        try: out[k] = ["ok", read(p)]
        except Exception as e: out[k] = ["raised", type(e).__name__]
        gc.collect()
    rw = [str(x.message)[:60] for x in ws if issubclass(x.category, ResourceWarning)]
print(json.dumps({"out": out, "resourcewarnings": len(rw)}))
'''
res = {}
for rev in (before, after):
    code = lift(rev)
    r = subprocess.run([sys.executable, "-X", "dev", "-c", child, json.dumps(files)], input=code, capture_output=True, text=True)
    res[rev] = json.loads(r.stdout); print(f"--- {rev}\n{code}{json.dumps(res[rev], indent=0)}")
same = res[before]["out"] == res[after]["out"]
print(f"TEXT READ PER FILE IDENTICAL: {same}; ResourceWarnings before={res[before]['resourcewarnings']} after={res[after]['resourcewarnings']}")
os.chmod(u, 0o600)
sys.exit(0 if same else 1)
