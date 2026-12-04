import json

from station import apply


def test_fingerprint_ignores_the_deck(repo):
    a = repo.git("rev-parse", "HEAD")
    b = repo.commit({"deck/niri.nix": "{ x = 1; }\n", "paint/watches.json": "{\"a\": 1}\n", "README.md": "hello\n"})
    assert apply.keel_fingerprint(repo, a) == apply.keel_fingerprint(repo, b)
    assert apply.keel_changes(repo, a, b) == []


def test_fingerprint_sees_the_keel(repo):
    a = repo.git("rev-parse", "HEAD")
    for change in ({"keel/boot.nix": "{ y = 2; }\n"}, {"RULES.md": "new rules\n"}, {"tools/x.py": "print()\n"}, {".github/workflows/ci.yml": "x\n"}):
        b = repo.commit(change)
        assert apply.keel_fingerprint(repo, a) != apply.keel_fingerprint(repo, b)
        a = b


def lock(rev, ref="nixos-26.11", owner="NixOS", name="nixpkgs"):
    return json.dumps(
        {
            "nodes": {
                "nixpkgs": {
                    "locked": {"lastModified": 1, "narHash": "sha256-x", "owner": owner, "repo": name, "rev": rev, "type": "github"},
                    "original": {"owner": "NixOS", "ref": ref, "repo": "nixpkgs", "type": "github"},
                },
                "root": {"inputs": {"nixpkgs": "nixpkgs"}},
            },
            "root": "root",
            "version": 7,
        }
    )


def test_official_update_passes_when_github_confirms(repo):
    a = repo.commit({"flake.lock": lock("a" * 40)})
    b = repo.commit({"flake.lock": lock("b" * 40)})
    ok, why = apply.official_lock_update(repo, a, b, verify=lambda *args: True)
    assert ok, why


def test_unconfirmed_or_foreign_updates_are_held(repo):
    a = repo.commit({"flake.lock": lock("a" * 40)})
    b = repo.commit({"flake.lock": lock("b" * 40)})
    assert not apply.official_lock_update(repo, a, b, verify=lambda *args: False)[0]
    c = repo.commit({"flake.lock": lock("c" * 40, owner="evil", name="nixpkgs")})
    assert not apply.official_lock_update(repo, b, c, verify=lambda *args: True)[0]
    d = repo.commit({"flake.lock": lock("d" * 40, ref="nixos-unstable")})
    assert not apply.official_lock_update(repo, b, d, verify=lambda *args: True)[0]


def test_lock_plus_other_keel_change_is_held(repo):
    a = repo.commit({"flake.lock": lock("a" * 40)})
    b = repo.commit({"flake.lock": lock("b" * 40), "keel/boot.nix": "{ z = 3; }\n"})
    assert not apply.official_lock_update(repo, a, b, verify=lambda *args: True)[0]
