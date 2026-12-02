#!/usr/bin/env bash
# Build a self-contained Amp Box release in ./box-release: a relocatable
# CPython, the locked runtime dependencies plus nextbench (with the built SPA),
# and nothing else. No source tree, tests, databases or credentials.
set -euo pipefail

out=box-release
rm -rf "$out" .box-build
mkdir -p "$out" .box-build

pnpm --dir src/nextbench/web/frontend install --frozen-lockfile
pnpm --dir src/nextbench/web/frontend build

# python-build-standalone interpreters run from any path.
uv python install 3.12.12 --install-dir .box-build/python --no-bin
cp -a .box-build/python/cpython-3.12*/. "$out/python"
python="$out/python/bin/python3"

uv export --frozen --no-dev --no-emit-project --no-header -o .box-build/requirements.txt
uv pip install --python "$python" --target "$out/site" --require-hashes -r .box-build/requirements.txt
uv build --wheel --out-dir .box-build/dist
uv pip install --python "$python" --target "$out/site" --no-deps .box-build/dist/nextbench-*.whl
# The release is read-only on the Box, so precompile with hash-based pycs;
# otherwise every start recompiles and can outlast the deploy's port wait.
"$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$out/site" "$out/python/lib"

test -f "$out/site/nextbench/web/frontend/dist/index.html"
rm -rf .box-build
