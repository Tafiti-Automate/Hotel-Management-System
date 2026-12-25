#!/usr/bin/env bash
# Install pinned browser-only development tools without modifying the dependency
# graph (especially Next) used by npm ci and the already-built application.
set -euo pipefail

if [[ ! -f package-lock.json || ! -d node_modules ]]; then
  echo 'Run this script from frontend after npm ci.' >&2
  exit 1
fi

expected_next="$(node -p "require('./package-lock.json').packages['node_modules/next'].version")"
assert_locked_next() {
  local actual
  actual="$(node -p "require('next/package.json').version")"
  if [[ "$actual" != "$expected_next" ]]; then
    printf 'Next.js build/runtime dependency mismatch: lock=%s, installed=%s\n' "$expected_next" "$actual" >&2
    exit 1
  fi
  printf 'Locked Next.js runtime: %s\n' "$actual"
}
assert_locked_next

packages=(playwright@1.56.1)
names=(playwright)
if [[ "${1:-}" == '--with-axe' ]]; then
  packages+=(axe-core@4.10.3)
  names+=(axe-core)
elif [[ $# -ne 0 ]]; then
  echo 'Usage: install-browser-test-tools.sh [--with-axe]' >&2
  exit 1
fi

tools_dir="$(mktemp -d "${RUNNER_TEMP:-/tmp}/axis-browser-tools.XXXXXX")"
(
  cd "$tools_dir"
  printf '{"name":"axis-browser-test-tools","private":true}\n' > package.json
  npm install --no-save --package-lock=false --ignore-scripts "${packages[@]}"
)
# ESM resolves these symlinks from frontend/scripts. Each package still resolves
# its own transitive dependencies from the isolated tooling directory.
for name in "${names[@]}"; do
  if [[ -e "node_modules/$name" || -L "node_modules/$name" ]]; then
    echo "Refusing to replace application dependency: $name" >&2
    exit 1
  fi
  ln -s "$tools_dir/node_modules/$name" "node_modules/$name"
done

node -e "if(require('playwright/package.json').version!=='1.56.1')process.exit(1)"
if [[ "${1:-}" == '--with-axe' ]]; then
  node -e "if(require('axe-core/package.json').version!=='4.10.3')process.exit(1)"
fi
assert_locked_next
# Never use npx here: invoke the already-installed pinned executable directly.
"$tools_dir/node_modules/.bin/playwright" install --with-deps chromium
assert_locked_next
