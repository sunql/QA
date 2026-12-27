"""R12.T05 offline counterexamples against the REAL gate decision code."""
from __future__ import annotations
import io, json, sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "backend"))
from app.utils import ci_failure_set, ci_judge
from app.utils.ci_failure_set import CiJob, collectRunFailures
from app.utils.ci_head import HeadFreshness
from app.utils.ci_surface import CiSurfaceInfo

TS = "2026-12-27T00:00:00.0000000Z "

def log(family: str, shard: int, nodeIds: list[str], *, status: int, truncated: bool = False, count_override: int | None = None) -> str:
    lines = []
    for n in nodeIds:
        lines.append(f"{TS}FAILED {n} - assert 1 == 2")
    if not truncated:
        n = len(nodeIds) if count_override is None else count_override
        lines.append(f"{TS}{n} failed, 118 passed, 3 skipped in 812.34s")
    lines.append(f"{TS}{family}_SHARD_DONE shard={shard} status={status}")
    return "\n".join(lines)

def run_result(jobs: list[tuple[int, str, str]], logs: dict[int, str]):
    ciJobs = [CiJob(jobId=j, name=n, conclusion=c) for j, n, c in jobs]
    return collectRunFailures(ciJobs, logs)

def stub_main(base_res, pr_res, *, fresh=True, fresh_reason=None):
    ci_failure_set.collectRunFromGithub = lambda repo, runId: base_res if runId == "111" else pr_res
    ci_failure_set.resolveCiSurface = lambda repo, b, p: CiSurfaceInfo(
        baseSha="a"*40, prSha="b"*40, mainTipSha="a"*40,
        changedFiles=(), mainAdvanceFiles=(), netChangedFiles=(),
        unattributedCiFiles=(), baseTrustError=None, error=None)
    ci_failure_set.resolveHeadFreshness = lambda repo, runId, runSha: HeadFreshness(
        isFresh=fresh, reason=fresh_reason, note=None)

def cli(base_res, pr_res, **kw):
    stub_main(base_res, pr_res, **kw)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = ci_failure_set.main(["--repo", "sunql/QA", "--base-run", "111", "--pr-run", "222"])
    return code, buf.getvalue()

def verdict_line(out: str) -> str:
    first = out.splitlines()[0] if out.splitlines() else ""
    reason = next((l for l in out.splitlines() if l.startswith("原因：") or l.startswith("净新增")), "")
    return f"{first} | {reason}"

ok = True
def check(name, got, want):
    global ok
    good = got == want
    ok = ok and good
    print(f"[{'PASS' if good else 'FAIL'}] {name}: got={got!r} want={want!r}")

# 1) complete zero-new
A = "app/tests/unit/test_a.py::test_one"
B = "app/tests/unit/test_b.py::test_two"
base = run_result([(1, "Backend / unit shard 0", "failure")], {1: log("UNIT", 0, [A, B], status=1)})
pr   = run_result([(11, "Backend / unit shard 0", "failure")], {11: log("UNIT", 0, [A, B], status=1)})
code, out = cli(base, pr)
check("1 zero-new exit", code, 0); print("   ", verdict_line(out))

# 2) new failure
pr2 = run_result([(11, "Backend / unit shard 0", "failure")], {11: log("UNIT", 0, [A, B, "app/tests/unit/test_c.py::test_new"], status=1)})
code, out = cli(base, pr2)
check("2 new-failure exit", code, 1); print("   ", verdict_line(out))

# 3) missing shard (coverage mismatch)
base3 = run_result([(1, "Backend / unit shard 0", "success"), (2, "Backend / unit shard 1", "success")],
                   {1: log("UNIT", 0, [], status=0), 2: log("UNIT", 1, [], status=0)})
pr3 = run_result([(11, "Backend / unit shard 0", "success")], {11: log("UNIT", 0, [], status=0)})
code, out = cli(base3, pr3)
check("3 missing-shard exit", code, 4); print("   ", verdict_line(out))

# 3b) cancelled shard -> unusable
pr3b = run_result([(11, "Backend / unit shard 0", "success"), (12, "Backend / unit shard 1", "cancelled")],
                  {11: log("UNIT", 0, [], status=0), 12: ""})
code, out = cli(base3, pr3b)
check("3b cancelled-shard exit", code, 2); print("   ", verdict_line(out))

# 4a) corrupt log: missing pytest summary line
pr4a = run_result([(11, "Backend / unit shard 0", "failure")], {11: log("UNIT", 0, [A], status=1, truncated=True)})
code, out = cli(base, pr4a)
check("4a corrupt-log(no summary) exit", code, 2); print("   ", verdict_line(out))

# 4b) corrupt log: summary count mismatch (says 1 failed, 2 FAILED lines)
pr4b = run_result([(11, "Backend / unit shard 0", "failure")], {11: log("UNIT", 0, [A, B], status=1, count_override=1)})
code, out = cli(base, pr4b)
check("4b corrupt-log(count mismatch) exit", code, 2); print("   ", verdict_line(out))

# 4c) corrupt artifact: log fetch raises RuntimeError -> unusable with explicit reason
ci_judge.fetchJobPayloads = lambda repo, runId: [{"id": 1, "name": "Backend / unit shard 0", "conclusion": "failure"}]
def boom(repo, jobId):
    raise RuntimeError("gh api failed: BlobNotFound")
ci_judge.fetchJobLog = boom
_, assessments = ci_judge.collectRunFromGithub("sunql/QA", "333")
a0 = assessments[0]
check("4c log-fetch-error usable", a0.isUsable, False)
check("4c log-fetch-error reason exposes fetch failure", "日志拉取失败" in (a0.unusableReason or ""), True)
print("    reason:", a0.unusableReason)

# 5) stale SHA late arrival (PR run is old commit; branch head moved on)
stale_result = run_result([(1, "Backend / unit shard 0", "success")], {1: log("UNIT", 0, [], status=0)})
code, out = cli(stale_result, stale_result, fresh=False,
               fresh_reason="PR run 222 跑的是 aaaa…，而分支当前 head 已是 bbbb… ⇒ run 已过期")
check("5 stale-sha exit", code, 3); print("   ", verdict_line(out))

# 6) same-SHA rerun: GitHub attaches the gate's own job to the triggering CI run
#    (job name `merge-gate / failure-set-diff`, any conclusion) -> must still be mergeable
pr6 = run_result([
    (11, "Backend / unit shard 0", "success"),
    (12, "merge-gate / failure-set-diff", "failure"),
], {11: log("UNIT", 0, [], status=0)})
base6 = run_result([(1, "Backend / unit shard 0", "success")], {1: log("UNIT", 0, [], status=0)})
code, out = cli(base6, pr6)
check("6 same-sha-rerun gate-job excluded exit", code, 0); print("   ", verdict_line(out))

# 6b) workflow contract: merge-gate concurrency cancels older attempt for the same head_sha
import yaml
wfPath = Path.cwd() / ".github" / "workflows" / "merge-gate.yml"
wf = yaml.safe_load(wfPath.read_text(encoding="utf-8"))
# YAML 1.1 turns bare `on` into True; concurrency is normal key
conc = wf.get("concurrency") or {}
print("    merge-gate concurrency:", conc)
check("6b merge-gate concurrency group keyed by head_sha", "head_sha" in str(conc.get("group")), True)
check("6b merge-gate cancel-in-progress", conc.get("cancel-in-progress"), True)

print("OVERALL:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
