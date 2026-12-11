# The profile

A profile is one project's answers to the setup interview. The engine and the hats read it. Nothing about a project is written anywhere else in Zuuba.

## The files here

| File | What it is |
|---|---|
| `schema.json` | The format: every setting, what it means and what it may hold. The one place settings are described. |
| `defaults.json` | The answers Zuuba proposes when the project has no reason to differ. Not a whole profile: it leaves out everything only the project can answer. |
| `example.json` | A whole profile for an invented project. It shows every setting. |
| `machine.schema.json` | The format of the small file each machine keeps about itself. |
| `example.machine.json` | A machine file for the invented project. |
| `check.py` | Says whether a file is a valid profile. |
| `test_check.py` | The tests. |

Where a profile lives, what it never holds, and why the format is what it is: `docs/decisions/0001-profile-format.md`.

## Checking a profile

```
python3 profile/check.py path/to/profile.json
python3 profile/check.py path/to/profile.json --machine path/to/machine.json
python3 profile/check.py profile/defaults.json --partial
```

`zuuba setup check` applies the same rules to a proposed profile, checks each stage of staged mode against its tool's driver, and leaves a valid one in the layout the engine writes.

It prints `{"ok": …, "errors": […]}` and exits 0 when valid, 1 when not, 2 when a file cannot be read. It needs nothing but the Python a Mac ships with.

Adding `"$schema"` to a profile, pointing at `schema.json`, makes most editors check the file and explain each setting as you type.

## Changing the format

Add the setting to `schema.json` with a description, show it in `example.json`, and add it to `defaults.json` only if it has an answer that suits any project. The tests refuse a setting with no description, an example that does not show every setting, and a schema keyword the checker does not enforce.

A setting kept only so that old profiles stay valid is marked `"deprecated": true` in `schema.json`, keeps a description saying what replaced it, and is left out of `example.json` and of the jobs each driver proposes (`DEFAULT_JOBS`), so no new profile gets it.

```
python3 -m unittest discover -s profile -p 'test_*.py'
```
