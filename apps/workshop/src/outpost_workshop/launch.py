"""Launching from a project (RFC-0059 section 6, build step P3a): the job held to the lab's own rules (`learning.job`) before the page records it with Mission Control.

Nothing here reaches Mission Control or a trainer, gives a go, or holds a token or a key. The page carries the checked job to Mission Control and tells the project which request it became
(`projects`, the event `launch`). `learning.approval` and `learning.importer` are forbidden to this app (scripts/check_boundaries.py). `learning` is imported where it is used."""
from .projects import ProjectError, bad

SHOWN = ("name", "kind", "accelerator", "memory_gb", "max_runtime")     # what a page may know of a trainer: never its host, user, key files or owner
# a job's parts in a person's words, and whether a change there can change what is learned (the others say where and how long it runs)
PARTS = (("repo", "Code", True), ("commit", "Version of the code", True), ("entry", "What it runs", True), ("smoke_entry", "Trial run", False), ("environment", "Packages", True),
         ("args", "Settings", True), ("inputs", "Data", True), ("profile", "Robot profile", True), ("resume_from", "Continues from", True), ("seed", "Seed", True), ("kind", "Kind", True),
         ("checkpoint_interval", "Saves every", True), ("max_runtime", "Longest run", True), ("smoke_runtime", "Longest trial run", False), ("gates", "Checks", False),
         ("trainer", "Machine", False), ("requirements", "Needs", False), ("out_dir", "Writes to", False), ("attempt", "Try", False))


def trainers_view(trainers) -> list:
    return [{k: getattr(t, k) for k in SHOWN} for t in trainers]


def _refused(message: str) -> ProjectError:
    return ProjectError(422, "job_refused", message)


def _job(doc, what: str):
    from learning import job as J
    from learning.errors import Refused
    if not isinstance(doc, dict):
        raise bad(f"{what} is a job.json document: an object")
    try:
        return J.Job.from_doc(doc)
    except Refused as e:
        raise _refused(str(e)) from None
    except RecursionError:
        raise _refused(f"{what} is nested too deeply") from None


def _parts(doc: dict) -> dict:
    import json
    flat = {**doc, **doc["recipe"]}
    out = {}
    for key, _, _ in PARTS:
        v = flat.get(key)
        if key == "args":
            v = " ".join([*(f"{flag} <{field}>" for field, flag in v["template"].items()), *v["extra"]])
        elif isinstance(v, (dict, list)):
            v = json.dumps(v, sort_keys=True, ensure_ascii=False) if v else None
        out[key] = None if v is None or v == "" else str(v)
    return out


def differences(doc: dict, parent: dict) -> list:
    """Every part of the job that is not its parent's: [{part, word, was, now, learns}]. `learns` is whether it can change what is learned; more than one of those is not one change."""
    new, old = _parts(doc), _parts(parent)
    return [{"part": k, "word": word, "was": old[k], "now": new[k], "learns": learns} for k, word, learns in PARTS if new[k] != old[k]]


def check(project: dict, attempt: str, doc, parent_doc, trainers) -> dict:
    """The job as it would be recorded: `{job, job_id, trainer, unchecked, differences, changes, note, goal_sha256, locks_goal}`, or the first refusal in words. It writes nothing."""
    from learning import job as J
    from .projects import launchable
    launchable(project, attempt)
    job = _job(doc, "the job")
    report = J.validate(job, trainers)
    if not report.ok:
        raise _refused("; ".join(str(r) for r in report.refusals))
    if any(x["job_id"] == job.id for a in project["attempts"] for x in a["launches"]):      # the same words a second launch would get, before anything is recorded
        raise ProjectError(409, "already_launched", "this exact job was launched from this project already. Change something, or raise its `attempt` number to run it once more.")
    clean = job.to_doc()
    diff = None if parent_doc is None else differences(clean, _job(parent_doc, "the parent's job").to_doc())
    entry = next(t for t in trainers if t.name == job.trainer)
    sha = project["goal_sha256"]
    return {"job": clean, "job_id": job.id, "trainer": trainers_view([entry])[0], "unchecked": list(report.unchecked), "differences": diff,
            "changes": None if diff is None else sum(d["learns"] for d in diff), "goal_sha256": sha, "locks_goal": project["lock"] is None,
            "note": f"project {project['id']}, attempt {attempt}, goal sha256 {sha}"}      # ids and a hash only: Mission Control's screen shows no text a project's author typed
