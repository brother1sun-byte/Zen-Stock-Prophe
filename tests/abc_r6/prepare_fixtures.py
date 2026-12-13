"""Build offline, invented inputs for the Web acceptance test from the pinned R6 helpers."""
import argparse
import hashlib
import json
from pathlib import Path


MANIFEST_SHA = "FE64CE9469E54F87F52F90A13982A7FBB5C213F429ED0B53401B8E6A9C0C6CB3"
ROLES = {"candidate": "PLAN_REVIEW", "portfolio": "PLAN_REVIEW", "journal": "PLAN_REVIEW",
         "research": "RESEARCH", "px06": "OBSERVATION"}


def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest().upper() != digest:
        raise ValueError(f"Unexpected fixture source bytes for {path.name}")
    return data


def helpers(name, held):
    scope = {"__name__": "offline_fixture_helpers"}
    exec(compile(held[name], name, "exec"), scope)
    return scope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r6", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = json.loads(checked(args.r6 / "FIXED_MANIFEST.json", MANIFEST_SHA))
    held = {name: checked(args.r6 / name, spec["sha256"]) for name, spec in manifest["files"].items()}
    f = helpers("test_producer_connections_fixed.py", held)
    n = helpers("test_news_connections_fixed.py", held)
    sources = {key: held[name] for key, name in manifest["producerArtifacts"].items()}
    ctx = {"sources": sources, "fixtures": f}
    args.output.mkdir(parents=True, exist_ok=True)
    for scenario in ("A", "B", "missing-news", "no-original", "invalid-hash"):
        req = dict(version=f["VERSION"], retentionContract=f["RETENTION"], definition=f["definition"](),
                   now=f["AT"], artifacts=[], bindings=[], connections=[], checkBindings=[])
        req["definition"]["checks"] = []
        retained = dict(sources)
        for role, purpose in ROLES.items():
            spec, raw = f["fixture"](ctx, role, purpose)
            binding, wire = spec["bindings"][0], spec["connections"][0]
            check, link = spec["definition"]["checks"][0], spec["checkBindings"][0]
            input_ref, output_ref = role + "-input", role + "-output"
            retained[input_ref] = raw["input"]
            # The three real explicit consumer calls must produce their own outputs.
            if role in ("candidate", "px06"):
                retained[output_ref] = raw["output"]
            binding.update(id=role, inputRefs=[input_ref], outputRefs=[output_ref])
            binding["fieldRefs"][0]["artifactRef"] = output_ref
            wire.update(bindingId=role, inputRef=input_ref, outputRef=output_ref)
            check["id"] = role + "-check"
            link.update(checkId=check["id"], bindingIds=[role])
            req["bindings"].append(binding)
            req["connections"].append(wire)
            req["definition"]["checks"].append(check)
            req["checkBindings"].append(link)
        docs = [n["original"](i, sourceKind="official_primary" if i == 9 else "third_party_aggregator")
                for i in range(10)]
        req, retained = n["attach"](ctx, req, retained, docs, separate=True)
        if scenario == "B":
            n["edit"](ctx, req, retained, "news-capture",
                      lambda val: val["origins"][9]["fields"].update(source=None))
        if scenario == "missing-news":
            req["newsConnections"] = []
        if scenario == "no-original":
            del retained["original-0"]
        if scenario == "invalid-hash":
            retained["original-0"] += b" "
        source = args.output / scenario
        objects = source / "objects"
        objects.mkdir(exist_ok=True, parents=True)
        (source / "request.json").write_bytes(f["raw"](req))
        for record in req["artifacts"]:
            key = record["id"]
            if key in retained:
                (objects / record["sha256"].lower()).write_bytes(retained[key])
        print(scenario, len(req["artifacts"]), len(retained))
    (args.output / "unavailable").write_text("A file cannot supply a request directory.\n", encoding="ascii")


if __name__ == "__main__":
    main()
