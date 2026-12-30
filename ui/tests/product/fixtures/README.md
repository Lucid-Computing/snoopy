# Fixtures of the product's tests

Everything here is synthetic. The organisations and people named are invented.

`example/v1`, `v2` and `v3` are three versions of one audit plan, `subscription-use`, as its author would keep them in a git repository:

| File | What |
| --- | --- |
| `plan.yaml`, `steps/*.py` | The plan. The tests read this Python and never run it |
| `demo/results.json` | The values the author wrote in advance for a simulated run. Invented, and not part of the plan |
| `plan.json` | Not in a plan repository: the bytes Snoopy must build from the files above |

| Version | Bytes | Plan digest | At most |
| --- | --- | --- | --- |
| v1 | 3,814 | `sha256:95d08eedf0d29f0673ba0bd34107233282c148ab409a4507ebbc7f1ccd5888ac` | 98 bits |
| v2 | 4,032 | `sha256:f795ebca36b9710e0528dc502bd237dad6e0eb2832c77501c2e8482787585fe1` | 131 bits |
| v3 | 4,075 | `sha256:e637936c063c282ad56edc4c167e25f1ff3df5f96d76ecc77a398274064cab0e` | 131 bits |

The digests depend on every byte: do not format these files. `ui/pyproject.toml` keeps ruff out of this folder for that reason.

`state-v1/` is a state folder as the first version of the product wrote it, for `test_product_migrate.py`: repository addresses under `git.example`, invented people, keys made for it and thrown away. It holds

- `subscription-use`: three proposals with five requests for changes (one replaced by a second one on the same version, one answered by a version, one followed by the auditor's signature, one ended by going back, one open), two threads that are both called `t1`, version 2 signed by both, a commit that did not build, and three runs, two of them begun in the same second and one interrupted;
- `session-lengths`: a review that cannot be read; its version is a copy of the first one of `subscription-use`;
- `weekly-totals`: a plan that cannot be read.

Its runs are in `ran/`, because git ignores a folder named `runs`; the test gives the folder its name back. Run `20261228T110900Z-a1b2c3` keeps its frozen plan and trust file, the others only their record.
