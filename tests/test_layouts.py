"""Auto path detection works for common repository layouts without any quality-gate.yml."""

from quality_gate.common import load_config, nearest_root, ts_roots


def test_src_layout(repo):
    repo.write('src/shop/__init__.py', '')
    repo.write('tests/test_shop.py', '')
    paths = load_config()['paths']
    assert paths['python_source'] == ['src']
    assert paths['python_tests'] == ['tests']


def test_flat_package_with_test_folder(repo):
    repo.write('shop/__init__.py', '')
    repo.write('shop/test/test_cart.py', '')
    repo.write('node_modules/x/tests/a.py', '')      # ignored
    repo.write('.venv/lib/tests/b.py', '')           # ignored
    paths = load_config()['paths']
    assert paths['python_source'] == ['.']
    assert paths['python_tests'] == ['shop/test']


def test_packages_in_subfolders_become_source_roots(repo):
    repo.write('services/billing/billing/__init__.py', '')
    repo.write('services/billing/billing/core/__init__.py', '')
    repo.write('services/billing/tests/__init__.py', '')
    repo.write('services/auth/auth/__init__.py', '')
    assert load_config()['paths']['python_source'] == ['services/auth', 'services/billing']


def test_monorepo_with_several_apps(repo):
    repo.write('apps/frontend/package.json', '{}')
    repo.write('apps/admin/package.json', '{}')
    repo.write('native/engine/CMakeLists.txt', '')
    repo.write('native/CMakeLists.txt', '')
    config = load_config()
    assert config['paths']['cpp_root'] == 'native'          # top-most CMake project
    groups = ts_roots(config, ['apps/frontend/src/App.tsx', 'apps/admin/src/a.ts', 'scripts/build.js'])
    assert groups == {'apps/frontend': ['apps/frontend/src/App.tsx'], 'apps/admin': ['apps/admin/src/a.ts'],
                      '.': ['scripts/build.js']}


def test_explicit_paths_still_win(repo):
    repo.write('apps/web/package.json', '{}')
    repo.write('quality-gate.yml', 'paths:\n  ts_root: apps/web\n  python_source: [lib]\n')
    config = load_config()
    assert config['paths']['python_source'] == ['lib']
    assert ts_roots(config, ['apps/web/a.ts', 'other/b.ts']) == {'apps/web': ['apps/web/a.ts']}


def test_nearest_root(repo):
    repo.write('a/package.json', '{}')
    assert nearest_root('a/b/c/x.ts', 'package.json') == 'a'
    assert nearest_root('z/x.ts', 'package.json') == '.'
