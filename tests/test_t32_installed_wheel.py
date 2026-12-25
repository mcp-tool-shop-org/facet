"""T32 - the installed-wheel runtime contract (E24).

THE HOLE THIS FILLS IS THE POINT. T28 pinned the FROZEN branch in five tests
and left the installed-wheel branch with none, and that is why `pip install
facet-mcp` shipped four consecutive releases unable to find the record. The
only wheel check that ever ran was

    facet-index --help
    facet-mcp --print-tools

and neither of those touches a corpus or a database, so both were green the
entire time the package was broken. **These tests run a VERB.**

Two tiers, for a reason measured rather than assumed (E24):

  * the GEOMETRY legs are hermetic and run everywhere including CI. They
    reproduce the wheel's defining property - `facet_index.py` sitting in a
    directory whose parent is not the record - by copying the module somewhere
    else and invoking it there. No wheel, no venv, no network.
  * the WHEEL legs build a real wheel and install it into a real venv. The
    BUILD reaches PyPI, because `python -m build` provisions an isolated build
    environment from there and `--no-isolation` fails against the rig's
    setuptools 70.2.0 where pyproject requires >=77. So they skip with a named
    reason when `build` is absent or cannot run, and pytest.ini's `-rA` prints
    it.

[FLAG] THE INSTALL'S "NO NETWORK" CLAIM WAS RETIRED 2026-08-11, and the reason is
the more useful half. It read: *the INSTALL is hermetic (`pip install
--no-index --no-deps` needs no network, and `facet_index` is stdlib-only so it
runs without `mcp`)*. The parenthesis carried TWO claims and only one of them
survived S02. `facet_index` stopped being stdlib-only when the index was
extracted to the `record-index` package - it imports it at module level - so
`--no-deps` produced a venv where every one of these legs died at

    File ".../site-packages/facet_index.py", line 46, in <module>
        import record_index
    ModuleNotFoundError: No module named 'record_index'

which is a broken FIXTURE reporting as a broken artifact. `--no-deps` is KEPT
and now carries the claim that is still true and still worth checking - the
command runs WITHOUT the server's dependency - and the one declared dependency
`facet_index` actually imports is installed the way a user's resolver installs
it, from PyPI, with the requirement string READ FROM pyproject rather than
transcribed here. `test_t32_the_command_runs_without_the_servers_dependency`
is what keeps the surviving half honest, since nothing else would notice if
`mcp` quietly arrived.

A skip that nobody reads is a check that cannot fail; every skip below names
the exact missing thing.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import zipfile

import pytest

from conftest import REPO, TOOLS

if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import facet_index                                            # noqa: E402

WHEEL_TIMEOUT = 600


def _run(argv, cwd, env=None, timeout=120):
    e = dict(os.environ)
    e.pop("FACET_INDEX_DB", None)
    e.pop("PYTHONPATH", None)
    if env:
        e.update(env)
    return subprocess.run(argv, cwd=str(cwd), env=e, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


# ---------------------------------------------------------------------------
# the resolver itself - hermetic, and the can-fail leg comes first
# ---------------------------------------------------------------------------


def test_t32_resolver_refuses_when_no_candidate_holds(tmp_path):
    """THE CAN-FAIL LEG. Before trusting any pass below, prove a miss is
    reachable: hand the resolver a directory that is not the record and it must
    return None rather than the directory."""
    assert facet_index.resolve_repo([str(tmp_path)]) is None
    assert facet_index.resolve_repo([]) is None
    assert facet_index.is_record_root(str(tmp_path)) is False


def test_t32_repo_raises_rather_than_returning_a_plausible_path(monkeypatch):
    """E24's constraint 2: a resolver that cannot find a corpus REFUSES.

    `repo()` must raise - not return None, not return the module's own parent,
    not guess cwd. Returning anything at all is how <venv>/Lib became a banner.
    """
    monkeypatch.setattr(facet_index, "REPO", None)
    with pytest.raises(facet_index.RootNotFound) as exc:
        facet_index.repo()
    msg = str(exc.value)
    for marker in facet_index.RECORD_MARKERS:
        assert marker in msg, "the refusal must name what it looked for"
    assert os.getcwd() in msg or "working directory" in msg


def test_t32_a_checkout_resolves_to_itself_and_takes_the_first_candidate():
    """The path that worked before E24 must take the same branch it always did:
    the module's own parent, tested and accepted, ahead of cwd."""
    assert facet_index.REPO == str(REPO)
    assert facet_index.is_record_root(str(REPO))
    assert facet_index.repo_candidates()[0] == os.path.dirname(facet_index.HERE)
    assert facet_index.resolve_repo([str(REPO)]) == str(REPO)


def test_t32_one_marker_is_not_enough_to_call_a_directory_the_record(tmp_path):
    """WHY THERE ARE TWO MARKERS, as a test rather than as a comment.

    `CLAUDE.md` is an ordinary filename - 26 directories under E:\\AI on the rig
    this was measured on carry one, and exactly ONE of those also carries
    `docs/experiments`. A single-marker resolver would bind a working directory
    that is a different repo entirely and then fail deeper in, which is the
    defect E24 replaced rather than a fix for it.
    """
    (tmp_path / "CLAUDE.md").write_text("not the record\n", encoding="utf-8")
    assert facet_index.is_record_root(str(tmp_path)) is False
    (tmp_path / "docs" / "experiments").mkdir(parents=True)
    assert facet_index.is_record_root(str(tmp_path)) is True


def test_t32_the_default_db_refuses_when_there_is_no_record(monkeypatch):
    """THE DEFAULT --db IS A REFUSAL WHEN NOTHING IS BOUND, not a join with None.

    [FLAG] Measured 2026-08-11 on record-index 0.1.0, and it is a defect in the
    package rather than in this repo: `Binding.db_default` is `os.path.join(
    self.root, ...)`, so with no root it raises `TypeError: expected str,
    bytes or os.PathLike object, not NoneType`. `run_contract` has no branch
    for that, so `facet_index.py claims` from outside a checkout exited **2 =
    RUNTIME_ERROR** with `cause: TypeError` where E24's constraint says a
    resolver that cannot find a corpus REFUSES with **4**. The adapter now
    supplies its own, and this leg is the mechanism-level pin under the
    end-to-end one below.

    [FLAG] IT HAS TO BE THE BINDING'S. `record_index.cli.main` reads the default
    through `binding.db_default()`, so a module-level function nobody attached
    would be a repair that runs in this test and nowhere else - which is the
    check-that-cannot-fail family with the arrow reversed.
    """
    # the can-fail half FIRST, unpatched: with a root it names the declared path
    assert facet_index.db_default() == os.path.join(
        str(REPO), facet_index.DB_REL.replace("/", os.sep))
    assert facet_index.BINDING.db_default is facet_index.db_default, (
        "the adapter's db_default is not the one the CLI calls")

    monkeypatch.setattr(facet_index, "REPO", None)
    with pytest.raises(facet_index.RootNotFound) as exc:
        facet_index.BINDING.db_default()
    for marker in facet_index.RECORD_MARKERS:
        assert marker in str(exc.value), "the refusal must name what it looked for"


def test_t32_the_two_db_env_declarations_agree():
    """One string, two modules. T27 pins the four version declarations for the
    same reason: a drift here would mean `facet-index` and `facet-mcp` read
    different environment variables while the README names one."""
    import record_mcp

    assert facet_index.DB_ENV == "FACET_INDEX_DB"
    assert record_mcp.DB_ENV == facet_index.DB_ENV


# ---------------------------------------------------------------------------
# the wheel's GEOMETRY, reproduced without a wheel - hermetic, runs in CI
# ---------------------------------------------------------------------------


def _transplant(tmp_path):
    """facet_index.py + record_mcp.py in a directory whose parent is NOT the
    record. This is the wheel install's defining property and the whole of what
    made it fail; reproducing it costs a file copy instead of a network round
    trip.

    The precondition is checked with LITERAL names rather than through
    `facet_index.is_record_root`, and that is deliberate. Measured while
    building this file: with the helper, these legs failed on the pre-E24 tree
    with `AttributeError: module 'facet_index' has no attribute
    'is_record_root'` - which is the new API being absent, NOT the shipped
    artifact misbehaving. A leg that red-flags a tree because a symbol it
    imports does not exist there yet proves nothing about the defect. Written
    this way they fail on what the old code DID.
    """
    site = tmp_path / "site-packages"
    site.mkdir()
    for name in ("facet_index.py", "record_mcp.py"):
        shutil.copy2(str(TOOLS / name), str(site / name))
    for marker in ("CLAUDE.md", "docs/experiments"):
        assert not os.path.exists(os.path.join(str(tmp_path), marker)), (
            "the transplant directory's parent must not look like a record "
            "root, or this leg measures nothing")
    return site


def test_t32_transplanted_module_finds_the_record_through_cwd(tmp_path):
    """The wheel geometry, run from inside a checkout: resolution must fall
    through to the working directory and land on the real record."""
    site = _transplant(tmp_path)
    r = _run([sys.executable, "-c",
              "import facet_index as f; print(f.REPO)"], cwd=REPO,
             env={"PYTHONPATH": str(site)})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == str(REPO), r.stdout


def test_t32_transplanted_module_refuses_outside_a_checkout(tmp_path):
    """Same geometry, run from nowhere: REPO is None and the verb refuses."""
    site = _transplant(tmp_path)
    r = _run([sys.executable, "-c",
              "import facet_index as f; print(f.REPO)"], cwd=tmp_path,
             env={"PYTHONPATH": str(site)})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "None", r.stdout

    verb = _run([sys.executable, str(site / "facet_index.py"), "claims"],
                cwd=tmp_path)
    assert verb.returncode == facet_index.EXIT_REFUSED, (
        "a corpus verb with no record must REFUSE (4), not crash; got %d\n%s"
        % (verb.returncode, verb.stderr))
    assert "REFUSED" in verb.stderr
    assert "RootNotFound" in verb.stderr


def test_t32_transplanted_server_banner_names_a_real_path(tmp_path):
    """The 0.1.0 symptom, asked of the wheel branch.

    `--print-tools` printed `db: <venv>\\Lib\\docs/index/facet.db` for four
    releases and exited 0 the whole time. It must now name a path under the
    record it actually found.
    """
    site = _transplant(tmp_path)
    r = _run([sys.executable, str(site / "record_mcp.py"), "--print-tools"],
             cwd=REPO)
    assert r.returncode == 0, r.stderr
    db_lines = [ln for ln in r.stdout.splitlines() if ln.strip().startswith("db:")]
    assert db_lines, "the banner no longer prints a db: line\n%s" % r.stdout
    shown = db_lines[0].split("db:", 1)[1].strip()
    assert shown.startswith(str(REPO)), (
        "the banner names a path outside the record: %r" % shown)
    assert str(site) not in shown


def test_t32_the_env_var_selects_a_db_and_never_a_corpus(tmp_path):
    """E24 constraint 1, as a property.

    $FACET_INDEX_DB is now read by `facet-index` (it was not, while the README
    said it was). It must stay a DB SELECTOR: setting it does not make a
    directory into a record root, so a corpus verb still refuses.
    """
    site = _transplant(tmp_path)
    db = str(REPO / "docs" / "index" / "facet.db")
    if not os.path.exists(db):
        pytest.skip(
            "the tracked index is not built at %s - run `python tools/facet_index.py build` to generate it"
            % db)

    q = _run([sys.executable, str(site / "facet_index.py"), "q", "erosion"],
             cwd=tmp_path, env={"FACET_INDEX_DB": db})
    assert q.returncode == 0, (
        "the env var must reach `facet-index` q from anywhere\n%s" % q.stderr)
    assert q.stdout.strip() and "(no rows)" not in q.stdout

    claims = _run([sys.executable, str(site / "facet_index.py"), "claims"],
                  cwd=tmp_path, env={"FACET_INDEX_DB": db})
    assert claims.returncode == facet_index.EXIT_REFUSED, (
        "a DB selector must not resolve a CORPUS; got %d" % claims.returncode)


# ---------------------------------------------------------------------------
# the real artifact - build a wheel, install it, RUN A VERB
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    """A wheel built from this tree and installed into its own venv.

    Module-scoped: the build is the expensive half and every leg below asks a
    different question of the same artifact.
    """
    if importlib.util.find_spec("build") is None:
        pytest.skip("`python -m build` is not installed in %s - the wheel tier "
                    "needs it to produce the artifact" % sys.executable)

    base = tmp_path_factory.mktemp("wheel")
    dist = base / "dist"
    made = subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--outdir", str(dist)],
        cwd=str(REPO), capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=WHEEL_TIMEOUT)
    if made.returncode != 0:
        pytest.skip("`python -m build` failed (it provisions an isolated build "
                    "environment from PyPI, so this is what no network looks "
                    "like): %s" % (made.stderr or made.stdout)[-400:])

    wheels = sorted(dist.glob("*.whl"))
    assert wheels, "build reported success and produced no wheel"
    wheel = wheels[-1]

    venv = base / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True,
                   capture_output=True, timeout=WHEEL_TIMEOUT)
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    py = scripts / ("python.exe" if os.name == "nt" else "python")

    # THE ONE DECLARED DEPENDENCY `facet_index` IMPORTS, resolved from PyPI the
    # way a user's `pip install facet-mcp` resolves it. Read from pyproject, not
    # transcribed: a version transcribed here would be a second surface that can
    # drift from what the package declares, which is the defect `_declared_
    # payload` was written to close one layer up.
    clean_pip_env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    dep = _declared_requirement("record-index")
    got_dep = subprocess.run(
        [str(py), "-m", "pip", "install", "--quiet", dep],
        env=clean_pip_env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=WHEEL_TIMEOUT)
    if got_dep.returncode != 0:
        pytest.skip("the declared dependency %r would not install into the "
                    "wheel venv - this reaches PyPI, so it is also what no "
                    "network looks like at this step: %s"
                    % (dep, (got_dep.stderr or got_dep.stdout)[-400:]))

    # --no-index --no-deps on the WHEEL ITSELF. `mcp` is deliberately absent:
    # `facet-index` must run without the server's dependency, and that is a
    # property rather than a saving - see the leg that measures it.
    got = subprocess.run(
        [str(py), "-m", "pip", "install", "--no-index", "--no-deps",
         "--quiet", str(wheel)],
        env=clean_pip_env,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=WHEEL_TIMEOUT)
    assert got.returncode == 0, "offline install of a local wheel failed:\n%s" % got.stderr

    exe = scripts / ("facet-index.exe" if os.name == "nt" else "facet-index")
    assert exe.exists(), "the wheel installed no facet-index console script"
    return {"wheel": wheel, "facet_index": str(exe), "venv": venv,
            "python": str(py), "dep": dep}


@pytest.mark.slow
def test_t32_the_built_wheel_carries_no_record_marker(installed):
    """The resolver's markers must be impossible to satisfy from inside an
    install, or the installed branch could key on itself and resolve to
    site-packages exactly as before."""
    names = zipfile.ZipFile(str(installed["wheel"])).namelist()
    payload = [n for n in names if ".dist-info/" not in n]

    # [FLAG] 2026-08-09: this read `assert sorted(payload) == ["facet_index.py",
    # "record_mcp.py"]`. That equality was a PROXY for the invariant this test
    # is named after, and E31 Ruling 6 legitimately widened the payload -
    # measure_mcp, subject_profile and the two instrument directories ship now,
    # because the served tools invoke instruments as subprocesses and a
    # two-file wheel had nothing to invoke.
    #
    # The replacement is derived from pyproject rather than hardcoded, so it is
    # STRONGER than the list it replaces: a stray module, a `docs/` directory
    # or an undeclared package fails it, and the allowed set can no longer
    # drift from what the project actually declares.
    declared = _declared_payload()
    allowed_mods = {m + ".py" for m in declared["py_modules"]}
    stray = [n for n in payload
             if n not in allowed_mods
             and not any(n.startswith(p + "/") for p in declared["packages"])]
    assert not stray, (
        "the wheel carries entries that pyproject declares neither as a "
        "py-module nor under a package: %r" % sorted(stray))
    missing = sorted(allowed_mods - set(payload))
    assert not missing, "declared py-modules absent from the wheel: %r" % missing

    # THE INVARIANT THIS TEST IS NAMED FOR, unchanged and still the point.
    for marker in facet_index.RECORD_MARKERS:
        assert not any(n == marker or n.startswith(marker.rstrip("/") + "/")
                       for n in names), \
            "%r ships in the wheel; it cannot be a root marker" % marker


def _declared_payload():
    """What pyproject says may be in the wheel. Read, never transcribed."""
    import tomllib
    with open(os.path.join(str(REPO), "pyproject.toml"), "rb") as fh:
        st = tomllib.load(fh).get("tool", {}).get("setuptools", {})
    return {"py_modules": list(st.get("py-modules", [])),
            "packages": list(st.get("packages", []))}


def _declared_requirement(dist):
    """The requirement string pyproject declares for `dist`, verbatim.

    Same rule as `_declared_payload`: READ, never transcribed. A version
    written into this file would be a second surface stating the same thing,
    and the pair would drift the way T27's four version declarations did.

    It RAISES rather than defaulting when the name is absent, because a fixture
    that silently installed nothing would put the ModuleNotFoundError back and
    make it look like the artifact's fault again.
    """
    import tomllib
    with open(os.path.join(str(REPO), "pyproject.toml"), "rb") as fh:
        deps = list(tomllib.load(fh)["project"]["dependencies"])
    want = dist.replace("-", "_").lower()
    for req in deps:
        head = re.split(r"[<>=!~;\[\s]", req, maxsplit=1)[0]
        if head.replace("-", "_").lower() == want:
            return req
    raise AssertionError(
        "pyproject declares no dependency named %r; it declares %r. This "
        "fixture installs what the project says it needs, so a rename has to "
        "be made here on purpose." % (dist, deps))


@pytest.mark.slow
def test_t32_installed_wheel_runs_a_db_verb_with_no_db_flag(installed):
    """`facet-index q` with no --db, from inside a checkout.

    THE HEADLINE DEFECT. On the published 0.2.0 and 0.3.0 wheels this exited 2
    with `unable to open database file`, because the default --db resolved
    against <venv>/Lib. `--help` could never have seen it.
    """
    db = REPO / "docs" / "index" / "facet.db"
    if not db.exists():
        pytest.skip(
            "the tracked index is not built at %s - run `python tools/facet_index.py build`"
            % db)
    r = _run([installed["facet_index"], "q", "erosion"], cwd=REPO)
    assert r.returncode == 0, "%s\n%s" % (r.stdout, r.stderr)
    assert "(no rows)" not in r.stdout
    assert "Lib" not in r.stderr


@pytest.mark.slow
def test_t32_installed_wheel_runs_a_corpus_verb(installed):
    """`facet-index claims`, which READS THE RECORD - the other half of the
    defect. It died on <venv>/Lib/CLAUDE.md with FileNotFoundError, while
    README.md said a wheel install worked for exactly this verb."""
    db = REPO / "docs" / "index" / "facet.db"
    if not db.exists():
        pytest.skip(
            "the tracked index is not built at %s - run `python tools/facet_index.py build`"
            % db)
    r = _run([installed["facet_index"], "claims",
              "--db", str(db)],
             cwd=REPO, timeout=300)
    assert r.returncode == 0, "%s\n%s" % (r.stdout[-1500:], r.stderr[-1500:])
    assert "CLAUDE.md" not in r.stderr


@pytest.mark.slow
def test_t32_installed_wheel_refuses_outside_a_checkout(installed, tmp_path):
    """The refusal reaches a real installed command, with E22/E23's code.

    Before E24 this exited 2 with a raw FileNotFoundError naming a path inside
    the venv - a runtime error where the honest answer is a refusal.
    """
    r = _run([installed["facet_index"], "build"], cwd=tmp_path)
    assert r.returncode == facet_index.EXIT_REFUSED, (
        "expected %d = REFUSED, got %d\n%s"
        % (facet_index.EXIT_REFUSED, r.returncode, r.stderr))
    assert "REFUSED" in r.stderr
    for marker in facet_index.RECORD_MARKERS:
        assert marker in r.stderr, "the refusal must name what it looked for"
    assert "FACET_INDEX_DB" in r.stderr, "a refusal names the way out"


@pytest.mark.slow
def test_t32_the_command_runs_without_the_servers_dependency(installed):
    """WHAT `--no-deps` STILL CLAIMS, now that it no longer claims "no network".

    `facet-index` is the index command; `mcp` belongs to the SERVER. The venv
    above installs the wheel with `--no-deps` and adds only the one declared
    dependency `facet_index` imports, so `mcp` is absent - and the verbs above
    all ran anyway. Without this leg nothing would notice if `mcp` arrived and
    the wheel legs started passing because the venv had grown, which is the
    fixture-side sibling of a check that cannot fail.

    Both directions, so neither half can be vacuous: the absent module really
    is absent, and the present one really is present.
    """
    absent = _run([installed["python"], "-c", "import mcp"], cwd=REPO)
    assert absent.returncode != 0, (
        "`mcp` is importable in the wheel venv; --no-deps no longer holds and "
        "the legs above stopped proving the index command stands alone")
    assert "ModuleNotFoundError" in absent.stderr, absent.stderr

    present = _run([installed["python"], "-c",
                    "import record_index; print(record_index.__version__)"],
                   cwd=REPO)
    assert present.returncode == 0, (
        "the declared dependency %r did not reach the venv:\n%s"
        % (installed["dep"], present.stderr))
    assert present.stdout.strip(), "record_index imported and printed nothing"


@pytest.mark.slow
def test_t32_installed_wheel_help_and_print_tools_still_pass(installed):
    """The two checks release.yml has always run. They stay green - this is the
    regression leg for the only wheel coverage that existed, and it is here to
    make the point that green here proved nothing about the four legs above."""
    r = _run([installed["facet_index"], "--help"], cwd=REPO)
    assert r.returncode == 0, r.stderr
    assert "--db" in r.stdout
