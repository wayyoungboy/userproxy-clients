#!/usr/bin/env python3
"""Safely refresh a full static Mihomo subscription without logging secrets."""

import copy
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

import yaml


class UpdateError(Exception):
    """Messages are fixed diagnostic codes, never remote/configuration contents."""


def atomic_write(path, data):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix=".subscription-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def parse_config(raw):
    try:
        try:
            value = json.loads(raw)
        except ValueError:
            value = yaml.safe_load(raw)
    except Exception:
        raise UpdateError("invalid-yaml") from None
    if not isinstance(value, dict):
        raise UpdateError("invalid-config-mapping")
    return value


def merge_subscription(current, subscription):
    # Only subscription data changes. Listener/auth/UI and other host settings
    # stay under local control, including any future operational keys.
    for key in ("proxies", "proxy-groups", "rules"):
        if not isinstance(subscription.get(key), list) or not subscription[key]:
            raise UpdateError("empty-or-invalid-subscription-list")
    if any(subscription.get(k) for k in ("proxy-providers", "rule-providers", "sub-rules")):
        raise UpdateError("subscription-needs-provider-review")
    names = []
    for item in subscription["proxies"] + subscription["proxy-groups"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise UpdateError("invalid-proxy-or-group")
        names.append(item["name"])
    if len(names) != len(set(names)):
        raise UpdateError("duplicate-proxy-or-group-name")
    known = set(names) | {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE", "GLOBAL"}
    for group in subscription["proxy-groups"]:
        refs = group.get("proxies", [])
        if not isinstance(refs, list) or any(not isinstance(x, str) or x not in known for x in refs):
            raise UpdateError("invalid-group-reference")
    if any(not isinstance(x, str) for x in subscription["rules"]):
        raise UpdateError("invalid-rule")
    merged = copy.deepcopy(current)
    for key in ("proxies", "proxy-groups", "rules", "dns"):
        if key in subscription:
            merged[key] = copy.deepcopy(subscription[key])
    return merged


def check_selections(config, selections):
    groups = {g["name"]: g for g in config["proxy-groups"]}
    for name, selected in selections.items():
        if name == "GLOBAL":
            continue
        if name not in groups or selected not in groups[name].get("proxies", []):
            raise UpdateError("selected-route-missing-in-subscription")




class Updater:
    def __init__(self, config, state_dir):
        self.config = Path(config)
        self.state_dir = Path(state_dir)
        self.backups = self.state_dir / 'backups'
        self.pending = self.state_dir / 'pending.json'
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.allow_selected_route_fallback = True

    def target_runtime(self, config, runtime):
        target = copy.deepcopy(runtime)
        automatic = {g['name'] for g in config['proxy-groups'] if g.get('type') == 'url-test'}
        target['selections'] = {name: value for name, value in target['selections'].items() if name not in automatic}
        if self.allow_selected_route_fallback:
            groups = {g['name']: g for g in config['proxy-groups']}
            for name, selected in target['selections'].items():
                if name == 'GLOBAL':
                    continue
                if name not in groups:
                    raise UpdateError('selected-group-missing-in-subscription')
                members = groups[name].get('proxies', [])
                if selected not in members:
                    safe = [m for m in members if m not in
                            {'DIRECT', 'REJECT', 'REJECT-DROP', 'PASS', 'COMPATIBLE', 'GLOBAL'}]
                    if not safe:
                        if members == ['REJECT']:
                            target['selections'][name] = 'REJECT'
                            continue
                        raise UpdateError('selected-route-no-proxy-fallback')
                    target['selections'][name] = '美国' if '美国' in safe else safe[0]
        check_selections(config, target['selections'])
        return target


    def api(self, config, path, method="GET", body=None):
        payload = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(controller_url(config) + path, data=payload, method=method,
            headers={"Authorization": "Bearer " + str(config.get("secret", "")),
                     "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=30) as response:
                raw = response.read()
            return json.loads(raw) if raw else {}
        except Exception:
            raise UpdateError("controller-request-failed") from None

    def snapshot(self, config):
        proxies = self.api(config, "/proxies")["proxies"]
        selections = {k: v["now"] for k, v in proxies.items()
                      if v.get("type") == "Selector" or v.get("fixed")}
        mode = self.api(config, "/configs")["mode"]
        return {"selections": selections, "mode": mode}

    def restore_runtime(self, config, runtime):
        automatic = {g['name'] for g in config['proxy-groups'] if g.get('type') == 'url-test'}
        selections = {name: value for name, value in runtime['selections'].items() if name not in automatic}
        self.api(config, "/configs", "PATCH", {"mode": runtime["mode"]})
        proxies = self.api(config, "/proxies")["proxies"]
        for name, selected in selections.items():
            if name not in proxies or selected not in proxies[name].get("all", []):
                raise UpdateError("selected-route-unavailable-after-reload")
            if proxies[name].get("now") != selected:
                self.api(config, "/proxies/" + urllib.parse.quote(name, safe=""),
                         "PUT", {"name": selected})
        for name in automatic:
            self.api(config, '/proxies/' + urllib.parse.quote(name, safe=''), 'DELETE')
        verified = self.api(config, "/proxies")["proxies"]
        if any(verified.get(k, {}).get("now") != v for k, v in selections.items()):
            raise UpdateError("selected-route-not-preserved")


    def validate(self, candidate):
        try:
            result = subprocess.run(["/mihomo", "-t", "-d", str(self.config.parent), "-f", str(candidate)],
                                    capture_output=True, timeout=180)
        except Exception:
            raise UpdateError("config-validation-command-failed") from None
        if result.returncode:
            self.state_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
            atomic_write(self.state_dir / "validation.private.log", result.stdout + result.stderr)
            raise UpdateError("config-validation-failed")

    def reload(self, config):
        self.api(config, "/configs?force=true", "PUT",
                 {"path": str(self.config)})

    def healthy(self, config):
        authentication = (config.get("authentication") or [""])[0]
        settings = "proxy = " + json.dumps("http://127.0.0.1:" + str(config["mixed-port"])) + "\n"
        if authentication:
            settings += "proxy-user = " + json.dumps(authentication, ensure_ascii=False) + "\n"
        # Pass credentials through stdin, never argv or journal messages.
        for attempt in range(3):
            for url in ("https://www.gstatic.com/generate_204", "https://cp.cloudflare.com"):
                try:
                    result = subprocess.run(["curl", "--config", "-", "--noproxy", "",
                        "--silent", "--show-error", "--fail", "--connect-timeout", "5", "--max-time", "12",
                        "--output", "/dev/null", "--write-out", "%{http_code}", url],
                        input=settings, text=True, capture_output=True, timeout=15)
                    if result.returncode == 0 and result.stdout.strip() in ("200", "204"):
                        return True
                except subprocess.TimeoutExpired:
                    pass
            if attempt < 2:
                time.sleep(3)
        return False

    def recover(self):
        transaction = json.loads(self.pending.read_text())
        backup = self.backups / transaction["backup"]
        if backup.parent != self.backups or not backup.name.startswith("config-"):
            raise UpdateError("invalid-recovery-record")
        raw = backup.read_bytes()
        old = parse_config(raw)
        atomic_write(self.config, raw)
        self.reload(old)
        self.restore_runtime(old, transaction["runtime"])
        self.pending.unlink()

    def run(self, subscription, dry_run=False):
        for path in (self.state_dir, self.backups):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.chmod(0o700)
        with open(self.state_dir / "update.lock", "a") as lock:
            os.chmod(lock.name, 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return {"status": "busy"}
            if self.pending.exists():
                if dry_run:
                    raise UpdateError("pending-recovery-required")
                self.recover()
            original = self.config.read_bytes()
            current = parse_config(original)
            merged = merge_subscription(current, subscription)
            runtime = self.snapshot(current)
            target_runtime = self.target_runtime(merged, runtime)
            summary = {"nodes": len(merged["proxies"]), "groups": len(merged["proxy-groups"]),
                       "rules": len(merged["rules"])}
            if merged == current:
                return {"status": "unchanged", **summary}
            candidate = self.config.parent / ".subscription-candidate.yaml"
            try:
                # JSON is valid YAML and avoids interpreting hex IDs as numbers.
                payload = json.dumps(merged, ensure_ascii=False, indent=2).encode()
                atomic_write(candidate, payload)
                self.validate(candidate)
                if dry_run:
                    return {"status": "validated", **summary}
                # A broken current exit must not prevent installing tested replacements.
                # Capture the latest user selection just before the transition.
                runtime = self.snapshot(current)
                target_runtime = self.target_runtime(merged, runtime)
                if self.config.read_bytes() != original:
                    raise UpdateError("configuration-changed-during-update")
                stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
                backup = self.backups / ("config-" + stamp + ".yaml")
                atomic_write(backup, original)
                transaction = {"backup": backup.name, "runtime": runtime}
                atomic_write(self.pending, json.dumps(transaction, ensure_ascii=False).encode())
                try:
                    atomic_write(self.config, payload)
                    self.reload(merged)
                    self.restore_runtime(merged, target_runtime)
                    if not self.healthy(merged):
                        raise UpdateError("post-update-proxy-unhealthy")
                except BaseException as failure:
                    try:
                        self.recover()
                    except BaseException:
                        raise UpdateError("rollback-incomplete-manual-attention-required") from None
                    reason = str(failure) if isinstance(failure, UpdateError) else type(failure).__name__
                    raise UpdateError("update-failed-rolled-back: " + reason) from None
                self.pending.unlink()
                for stale in sorted(self.backups.glob("config-*.yaml"), reverse=True)[10:]:
                    stale.unlink()
                return {"status": "updated", "backup": backup.name,
                        "sha256": hashlib.sha256(payload).hexdigest(), **summary}
            finally:
                candidate.unlink(missing_ok=True)



def controller_url(config):
    address = config.get('external-controller', '')
    try:
        host, port = address.rsplit(':', 1)
        port = int(port)
        if not 1 <= port <= 65535:
            raise ValueError()
    except (ValueError, AttributeError):
        raise UpdateError('http-controller-required') from None
    if host in ('', '0.0.0.0', '*', '[::]'):
        host = '127.0.0.1'
    return 'http://' + host + ':' + str(port)
