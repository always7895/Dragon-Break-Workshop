"""Public GitHub discovery and unreviewed candidate intake; no credentials or asset downloads."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import urllib.parse

SCHEMA = "modops.github-discovery.v1"
OBSERVATIONS = "modops.github-candidate-observations.v1"


def watch(api, value, where):
    api._pv_obj(value, where, ("repo",), ("tag",))
    api._pv_retrieval({"route": "github-release", "repo": value["repo"], "tag": value.get("tag", "latest")}, where, {})
    return {"repo": value["repo"], "tag": value.get("tag", "latest")}


def key(value):
    return value["repo"].lower() + "#" + value.get("tag", "latest")


def request_input(api, data):
    api._pv_obj(data, "github discovery", (), ("queries", "watch_repos", "selections", "max_calls", "deadline_s"))
    def query(q, where):
        api._pv_obj(q, where, ("id", "query"), ("count",))
        api._pv_id(q["id"], where + ".id")
        api._pv_str(q["query"], where + ".query", limit=200)
        api._pv_int(q.get("count", 10), where + ".count", 1, 20)
    queries = data.get("queries", [])
    api._pv_list(queries, "github discovery.queries", 10, query)
    if len({q["id"] for q in queries}) != len(queries):
        api._pv_fail("github discovery.queries", "query ids must be unique")
    api._pv_list(data.get("watch_repos", []), "github discovery.watch_repos", 50, lambda v, w: watch(api, v, w))
    def selection(s, where):
        api._pv_obj(s, where, ("id", "repo", "asset_id", "family", "categories"), ("tag",))
        watch(api, {k: s[k] for k in ("repo", "tag") if k in s}, where)
        for field in ("id", "family"):
            api._pv_id(s[field], where + "." + field)
        api._pv_int(s["asset_id"], where + ".asset_id", 1, 2**63-1)
        api._pv_list(s["categories"], where + ".categories", 32, api._pv_id, 1)
    selections = data.get("selections", [])
    api._pv_list(selections, "github discovery.selections", 50, selection)
    if len({s["id"] for s in selections}) != len(selections) or len({(key(s), s["asset_id"]) for s in selections}) != len(selections):
        api._pv_fail("github discovery.selections", "selection ids and repository/asset pairs must be unique")
    if not queries and not data.get("watch_repos") and not selections:
        api._pv_fail("github discovery", "requires a search, watched repository or explicit asset selection")
    api._pv_int(data.get("max_calls", 11), "github discovery.max_calls", 1, 71)
    api._pv_int(data.get("deadline_s", 180), "github discovery.deadline_s", 10, 600)
    return data


def capture(api, request, request_id, binding, previous=None, fetch=False):
    request_input(api, request)
    tracked, pending = {}, []
    if previous is not None:
        if not isinstance(previous, dict) or previous.get("schema") != SCHEMA or previous.get("request_id") != request_id:
            api._pv_fail("previous github discovery", "snapshot schema/request id differs")
        rows = previous.get("tracked")
        api._pv_list(rows, "previous github discovery.tracked", 250, lambda v, w: None)
        for row in rows:
            api._pv_obj(row, "previous github track", ("repo", "tag", "metadata_sha256"))
            source = watch(api, {"repo": row["repo"], "tag": row["tag"]}, "previous github track")
            digest = row["metadata_sha256"]
            if digest is not None:
                api._pv_str(digest, "previous github fingerprint", re.compile(r"[0-9a-f]{64}"))
            if key(source) in tracked:
                api._pv_fail("previous github track", "duplicate repository/selector")
            tracked[key(source)] = source | {"metadata_sha256": digest}
        pending = previous.get("pending", [])
        api._pv_list(pending, "previous github pending", 250, lambda v, w: watch(api, v, w))
    queue = {}
    for row in pending + request.get("selections", []) + request.get("watch_repos", []) + list(tracked.values()):
        source = {"repo": row["repo"], "tag": row.get("tag", "latest")}
        queue.setdefault(key(source), source)
    out = {"schema": SCHEMA, "request_id": request_id, "status": "PLANNED", "qualification": "unreviewed",
           "queries": [], "records": [], "changes": [], "tracked": [], "pending": [], "omitted": [],
           "logical_calls": 0, "errors": [], "intake_gaps": [], "intake": None,
           "credentials_used": False, "asset_downloaded": False, "search_is_quality_score": False}
    def finish_tracking(observed):
        out["tracked"] = [row | {"metadata_sha256": tracked.get(k, {}).get("metadata_sha256")} for k, row in queue.items()]
        out["pending"] = [row for k, row in queue.items() if k not in observed]
    if not fetch:
        out["omitted"] = list(queue.values())[250:]
        queue = dict(list(queue.items())[:250])
        finish_tracking({})
        return out
    overall = api._AcqBudget(request.get("deadline_s", 180), "GitHub discovery")
    def get(path):
        if out["logical_calls"] >= request.get("max_calls", 11):
            raise api.ModopsError("DISCOVERY_CALL_LIMIT", "GitHub logical call budget exhausted", "DEFER")
        out["logical_calls"] += 1
        budget = api._AcqBudget(30, within=overall)
        response, host = api.acquire_get("https://api.github.com/" + path,
            {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}, redirects=False, budget=budget)
        try:
            if response.status == 404:
                return None  # unavailable/not public/no matching release, never evidence of deletion
            api._acq_answer(response, host, "public GitHub candidate metadata")
            return api._acq_json(response, host, "public GitHub candidate metadata", budget)
        finally:
            response.close()
    def error(exc, subject):
        out["errors"].append({"subject": subject, "code": getattr(exc, "code", "DISCOVERY_SOURCE_ERROR"), "detail": repr(exc)[:1000]})
    for query in request.get("queries", []):
        try:
            page = get("search/repositories?" + urllib.parse.urlencode({"q": query["query"], "per_page": query.get("count", 10), "page": 1}))
            if not isinstance(page, dict) or not isinstance(page.get("items"), list) or len(page["items"]) > 20:
                raise ValueError("malformed GitHub repository search")
            repos = []
            for item in page["items"]:
                source = watch(api, {"repo": item.get("full_name")}, "GitHub search result")
                repos.append(source["repo"])
                queue.setdefault(key(source), source)
            out["queries"].append({"id": query["id"], "query": query["query"], "total": page.get("total_count"),
                                   "incomplete": page.get("incomplete_results") is not False, "repos": repos})
        except Exception as exc:
            error(exc, "query:" + query["id"])
            break
    out["omitted"] = list(queue.values())[250:]
    queue = dict(list(queue.items())[:250])
    observed = {}
    for k, source in list(queue.items())[:30]:
        if out["errors"]:
            break
        try:
            repo = get("repos/" + source["repo"])
            release = None
            if repo is not None:
                if not isinstance(repo, dict) or repo.get("private") is not False or str(repo.get("full_name", "")).lower() != source["repo"].lower():
                    raise ValueError("repository identity/public visibility disagrees")
                selector = "latest" if source["tag"] == "latest" else "tags/" + urllib.parse.quote(source["tag"], safe="")
                release = get("repos/" + source["repo"] + "/releases/" + selector)
                if release is not None and (not isinstance(release, dict) or release.get("draft") is not False or
                        not isinstance(release.get("assets"), list) or len(release["assets"]) > 5000):
                    raise ValueError("release is not a public, bounded asset listing")
                if release is not None and source["tag"] != "latest" and release.get("tag_name") != source["tag"]:
                    raise ValueError("release tag differs from requested tag")
            payload = {"repository": repo, "release": release}
            raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
            stable_repo = {name: value for name, value in (repo or {}).items() if name not in
                           ("stargazers_count", "watchers", "watchers_count", "forks", "forks_count", "open_issues", "open_issues_count", "subscribers_count", "network_count")}
            stable_release = dict(release or {})
            stable_release["assets"] = [{name: value for name, value in asset.items() if name != "download_count"}
                                        for asset in (release or {}).get("assets", [])]
            digest = hashlib.sha256(json.dumps([stable_repo, stable_release], ensure_ascii=False, sort_keys=True,
                                              separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
            row = source | {"available": repo is not None, "release_available": release is not None, "metadata_sha256": digest,
                            "payload_sha256": hashlib.sha256(raw).hexdigest(), "payload_json_base64": base64.b64encode(raw).decode("ascii"),
                            "review_required": True}
            out["records"].append(row)
            if len(api.plan_json_bytes(out)) > api.NEW_PLAN_INPUT_LIMIT // 4:
                out["records"].pop()
                raise api.ModopsError("DISCOVERY_SIZE_LIMIT", "GitHub snapshot byte budget reached", "DEFER")
            prior = tracked.get(k, {}).get("metadata_sha256")
            out["changes"].append(source | {"kind": "new" if prior is None else "unchanged" if prior == digest else "changed",
                                          "previous_sha256": prior, "current_sha256": digest})
            tracked[k] = source | {"metadata_sha256": digest}
            observed[k] = payload
        except Exception as exc:
            error(exc, k)
            break
    finish_tracking(observed)
    entries = []
    for choice in request.get("selections", []):
        payload = observed.get(key(choice))
        if not payload or not payload["repository"] or not payload["release"]:
            out["intake_gaps"].append({"id": choice["id"], "reason": "no public matching release observed in this capture"})
            continue
        repo, release = payload["repository"], payload["release"]
        assets = [asset for asset in release["assets"] if asset.get("id") == choice["asset_id"]]
        entries.append({"family": choice["family"], "categories": choice["categories"],
                        "repo": {name: repo.get(name) for name in ("id", "full_name", "name", "private")},
                        "release": {name: release.get(name) for name in ("id", "tag_name", "draft", "prerelease")},
                        "assets": [{name: asset.get(name) for name in ("id", "name", "state", "digest")} for asset in assets],
                        "asset_id": choice["asset_id"]})
    if entries and not out["intake_gaps"]:
        data = {"schema": OBSERVATIONS, "id": request_id, "entries": entries}
        try:
            intake(api, data, binding)  # validate only; eventual catalogue binds the complete captured snapshot
            out["intake"] = data
        except api.ModopsError as exc:
            out["intake_gaps"].append({"reason": str(exc)})
    out["status"] = "PARTIAL" if out["errors"] or out["pending"] or out["omitted"] or any(q["incomplete"] for q in out["queries"]) else "CAPTURED"
    return out


def intake(api, data, binding):
    api._pv_obj(data, "GitHub observations", ("schema", "id", "entries"))
    api._pv_enum(data["schema"], "GitHub observations.schema", (OBSERVATIONS,))
    api._pv_id(data["id"], "GitHub observations.id")
    api._pv_str(binding["sha256"], "GitHub observations binding", re.compile(r"[0-9a-f]{64}"))
    api._pv_list(data["entries"], "GitHub observations.entries", 50, lambda v, w: None, 1)
    candidates = []
    for entry in data["entries"]:
        api._pv_obj(entry, "GitHub observation", ("family", "categories", "repo", "release", "assets", "asset_id"))
        api._pv_id(entry["family"], "GitHub observation.family")
        api._pv_list(entry["categories"], "GitHub observation.categories", 32, api._pv_id, 1)
        repo = api._pv_obj(entry["repo"], "GitHub repository", ("id", "full_name", "name", "private"))
        release = api._pv_obj(entry["release"], "GitHub release", ("id", "tag_name", "draft", "prerelease"))
        rid = api._pv_int(repo["id"], "GitHub repository.id", 1, 2**63-1)
        api._pv_int(release["id"], "GitHub release.id", 1, 2**63-1)
        if repo["private"] is not False or release["draft"] is not False or type(release["prerelease"]) is not bool:
            api._pv_fail("GitHub observation", "public non-draft release and explicit prerelease fact required")
        route = {"route": "github-release", "repo": repo["full_name"], "tag": release["tag_name"]}
        api._pv_retrieval(route, "GitHub retrieval", {})
        version = api._pv_version(release["tag_name"], "GitHub release.tag_name")
        name = api._pv_file_name(repo["name"], "GitHub repository.name")
        if name != repo["full_name"].split("/")[1]:
            api._pv_fail("GitHub observation", "repository name and identity disagree")
        aid = api._pv_int(entry["asset_id"], "GitHub asset_id", 1, 2**63-1)
        api._pv_list(entry["assets"], "GitHub assets", 5000, lambda v, w: None, 1)
        seen, chosen = set(), None
        for asset in entry["assets"]:
            api._pv_obj(asset, "GitHub asset", ("id", "name", "state", "digest"))
            ident = api._pv_int(asset["id"], "GitHub asset.id", 1, 2**63-1)
            if ident in seen:
                api._pv_fail("GitHub asset", "duplicate asset id")
            seen.add(ident)
            if ident == aid:
                chosen = asset
        if chosen is None or chosen["state"] != "uploaded":
            api._pv_fail("GitHub asset", "explicit chosen asset must be present and uploaded")
        filename = api._pv_file_name(chosen["name"], "GitHub asset.name", archive=True)
        digest = chosen["digest"]
        sha = digest[7:] if isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) else "unknown"
        candidates.append({"id": f"github.{rid}.{aid}", "name": name, "version": version,
            "family": entry["family"], "categories": entry["categories"],
            "source": {"community": "github", "page_url": "https://github.com/" + repo["full_name"] + "/releases/tag/" + urllib.parse.quote(version, safe=""),
                       "release": version, "file_id": str(aid), "file_name": filename, "sha256": sha, "hash_trust": "unverified", "retrieval": route},
            "rights": {"acquire": "unknown", "modify": "unknown", "translate": "unknown", "redistribute": "unknown", "evidence": []},
            "cost": "unknown", "runtime": {"supports": [], "status": "unknown", "evidence": []},
            "skse": {"plugins": "unknown", "status": "unknown", "evidence": []}, "install": {"fomod": "unknown", "choose": []},
            "resources": "unknown", "ranking": "unreviewed", "localization": {"zh_tw": "unknown"},
            "dependencies": "unknown", "conflicts": "unknown", "generators": "unknown"})
    result = {"schema": api.NEW_PLAN_CANDIDATES, "catalogue": {"id": data["id"], "qualification": "unreviewed", "reviewed_on": "unknown",
              "evidence": ["Captured source SHA256 " + binding["sha256"] + "; public metadata, not source authenticity, modification rights or compatibility; file choices/families are proposals"]},
              "candidates": candidates}
    api.plan_candidates(result)
    return result
