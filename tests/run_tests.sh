#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
test_dir=$(mktemp -d)
trap 'rm -rf "$test_dir"' EXIT
g++ -std=c++17 -Wall -Wextra -Werror tests/test_logic.cpp -o "$test_dir/logic"
"$test_dir/logic"
g++ -std=c++17 -Wall -Wextra -Werror -I tests/fakes tests/test_controller.cpp -o "$test_dir/controller"
"$test_dir/controller"
g++ -std=c++17 -Wall -Wextra -Werror -I tests/fakes tests/test_locked.cpp -o "$test_dir/locked"
"$test_dir/locked"
g++ -std=c++17 -Wall -Wextra -Werror -I tests/fakes tests/test_hs04n.cpp -o "$test_dir/hs04n"
"$test_dir/hs04n"
python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 -m compileall -q desktop
