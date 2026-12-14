"""C++ job: compiler warnings, clang-tidy, clang-format, cppcheck, team conventions."""

from __future__ import annotations

import json
import os
import re
import shlex
import tempfile
from pathlib import Path

from quality_gate.common import (
    CPP_EXT,
    CPP_HEADER_EXT,
    CPP_SOURCE_EXT,
    Finding,
    changed_files,
    filter_ext,
    load_config,
    run,
    tool_available,
    write_findings,
    write_notes,
)
from quality_gate.rule_map import cppcheck_rule, tidy_rule

BUILD_DIR = 'qg-build'
WARN_FLAGS = '-Wall -Wextra -Wunused -Wshadow'


def tidy_binary() -> str:
    """Return the clang-tidy executable, preferring the pinned version."""
    for name in ('clang-tidy-18', 'clang-tidy'):
        if tool_available(name):
            return name
    return 'clang-tidy'


def format_binary() -> str:
    """Return the clang-format executable, preferring the pinned version."""
    for name in ('clang-format-18', 'clang-format'):
        if tool_available(name):
            return name
    return 'clang-format'


def tidy_config(config: dict) -> str:
    """Generate the clang-tidy configuration from quality-gate.yml."""
    rules, style = config['rules'], config['style']
    checks = ','.join(
        [
            '-*',
            'bugprone-*',
            '-bugprone-easily-swappable-parameters',
            'cppcoreguidelines-owning-memory',
            'cppcoreguidelines-no-malloc',
            'cppcoreguidelines-pro-type-cstyle-cast',
            'google-readability-casting',
            'modernize-*',
            '-modernize-use-nodiscard',
            'readability-function-cognitive-complexity',
            'readability-function-size',
            'readability-identifier-naming',
            'readability-magic-numbers',
            'misc-unused-*',
        ]
    )
    options = {
        'readability-function-cognitive-complexity.Threshold': rules['complexity']['warn'],
        'readability-function-cognitive-complexity.DescribeBasicIncrements': 'false',
        'readability-function-size.ParameterThreshold': rules['parameters']['warn'],
        'readability-function-size.NestingThreshold': rules['nesting']['warn'],
        'readability-identifier-naming.FunctionCase': style['cpp_function_case'],
        'readability-identifier-naming.MethodCase': style['cpp_function_case'],
        'readability-identifier-naming.ClassCase': style['cpp_class_case'],
        'readability-identifier-naming.StructCase': style['cpp_class_case'],
        'readability-identifier-naming.VariableCase': 'lower_case',
        'readability-identifier-naming.ParameterCase': 'lower_case',
        'readability-magic-numbers.IgnoredIntegerValues': '0;1;2',
        'readability-magic-numbers.IgnoredFloatingPointValues': '0.0;0.5;1.0;2.0',
    }
    return json.dumps({'Checks': checks, 'CheckOptions': options})


def format_style(config: dict) -> str:
    """Return the clang-format style: the project's .clang-format, or one generated from quality-gate.yml."""
    root = config['paths']['cpp_root']
    for candidate in (Path(root, '.clang-format'), Path('.clang-format')):
        if candidate.exists():
            return f'file:{candidate}'
    style = config['style']
    text = (
        'BasedOnStyle: Google\n'
        f'IndentWidth: {style["indent"]}\n'
        f'ColumnLimit: {style["line_length"]}\n'
        'AccessModifierOffset: -2\n'
        'IncludeBlocks: Regroup\n'
        'IncludeCategories:\n'
        "  - Regex: '^\"'\n    Priority: 1\n"  # local headers first
        "  - Regex: '^<'\n    Priority: 2\n"  # then system/global headers
        'SortIncludes: CaseSensitive\n'
    )
    path = Path(tempfile.mkdtemp()) / '.clang-format'
    path.write_text(text)
    return f'file:{path}'


DIAG_RE = re.compile(
    r'^(?P<file>[^:\n]+):(?P<line>\d+):(?P<col>\d+): (?P<sev>warning|error): (?P<msg>.*?)(?: \[(?P<flag>[^\]]+)\])?$'
)


def relative(path: str) -> str:
    """Return a path relative to the repo root."""
    try:
        return os.path.relpath(os.path.realpath(path), os.path.realpath('.'))
    except ValueError:
        return path


def build_compile_db(config: dict, files: list[str]) -> tuple[list[Finding], list[str], str]:
    """Create compile_commands.json (CMake if available) and collect compiler warnings."""
    root = config['paths']['cpp_root']
    notes: list[str] = []
    findings: list[Finding] = []
    std = config['style']['cpp_std']
    if Path(root, 'CMakeLists.txt').exists() and tool_available('cmake'):
        configure = run(
            [
                'cmake',
                '-S',
                root,
                '-B',
                BUILD_DIR,
                '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON',
                '-DCMAKE_BUILD_TYPE=Debug',
                f'-DCMAKE_CXX_FLAGS={WARN_FLAGS}',
            ]
        )
        if configure.returncode != 0:
            notes.append('C++: CMake configure failed; using a generated compile database instead.')
        else:
            build = run(['cmake', '--build', BUILD_DIR, '-j', str(os.cpu_count() or 2)])
            findings += parse_compiler(build.stdout + build.stderr)
            if Path(BUILD_DIR, 'compile_commands.json').exists():
                return findings, notes, BUILD_DIR
    # Fallback: one entry per source file with the include folders guessed from the layout.
    Path(BUILD_DIR).mkdir(exist_ok=True)
    includes = [f'-I{p}' for p in (root, f'{root}/include', f'{root}/src') if Path(p).is_dir()]
    entries = []
    sources = [f for f in files if f.endswith(CPP_SOURCE_EXT)] or [
        str(p) for p in Path(root).rglob('*.cpp') if 'qg-build' not in str(p)
    ][:50]
    for src in sources:
        cmd = ['clang++', f'-std={std}', *WARN_FLAGS.split(), *includes, '-c', src]
        entries.append({'directory': os.getcwd(), 'file': src, 'command': shlex.join(cmd)})
        result = run([*cmd, '-fsyntax-only'])
        findings += parse_compiler(result.stderr)
    Path(BUILD_DIR, 'compile_commands.json').write_text(json.dumps(entries, indent=1))
    notes.append('C++: no CMake project found; compile database generated from the folder layout.')
    return findings, notes, BUILD_DIR


BUG_FLAGS = (
    '-Wmismatched',
    '-Wuninitialized',
    '-Wmaybe-uninitialized',
    '-Wnull-dereference',
    '-Wreturn-type',
    '-Wfree-nonheap-object',
    '-Wuse-after-free',
    '-Wdangling',
    '-Warray-bounds',
    '-Wstringop',
)


def compiler_rule(flag: str) -> str:
    """Map a compiler warning flag to a rule: unused -> dead-code, likely bugs -> cpp-bugs, rest -> type-errors."""
    if 'unused' in flag:
        return 'dead-code'
    if flag.startswith(BUG_FLAGS):
        return 'cpp-bugs'
    return 'type-errors'


def parse_compiler(output: str) -> list[Finding]:
    """Convert gcc/clang warnings and errors into findings (warnings count as errors)."""
    findings, seen = [], set()
    for row in output.splitlines():
        match = DIAG_RE.match(row.strip())
        if not match or not match['file'].endswith(CPP_EXT):
            continue
        key = (match['file'], match['line'], match['msg'])
        if key in seen:
            continue
        seen.add(key)
        flag = match['flag'] or ''
        rule = compiler_rule(flag)
        findings.append(
            Finding(
                rule=rule,
                tool='compiler',
                code=flag or match['sev'],
                file=relative(match['file']),
                line=int(match['line']),
                scope='line',
                severity_hint='block' if rule == 'cpp-bugs' else None,
                message=f'{match["sev"]}: {match["msg"]}',
            )
        )
    return findings


SIZE_NOTE_RE = re.compile(
    r'note: (\d+) parameters \(threshold (\d+)\)|note: nesting level (\d+) starts here '
    r'\(threshold (\d+)\)'
)
COGNITIVE_RE = re.compile(r'cognitive complexity of (\d+)')


def run_clang_tidy(config: dict, files: list[str], build_dir: str) -> list[Finding]:
    """Run clang-tidy on the translation units that cover the changed files."""
    db = json.loads(Path(build_dir, 'compile_commands.json').read_text())
    units = {relative(os.path.join(e['directory'], e['file'])) for e in db}
    targets = [f for f in files if f.endswith(CPP_SOURCE_EXT) and f in units]
    if any(f.endswith(CPP_HEADER_EXT) for f in files):
        targets = sorted(units)[:40]  # headers are analysed through the units that include them
    if not targets:
        return []
    repo = re.escape(os.path.realpath('.'))
    cmd = [
        tidy_binary(),
        '-p',
        build_dir,
        f'--config={tidy_config(config)}',
        f'--header-filter=^{repo}/',
        '--quiet',
        *targets,
    ]
    result = run(cmd)
    findings, seen = [], set()
    rows = (result.stdout + '\n' + result.stderr).splitlines()
    for i, row in enumerate(rows):
        match = DIAG_RE.match(row.strip())
        if not match or not match['flag']:
            continue
        path = relative(match['file'])
        if path.startswith(('qg-build', '..')):
            continue
        line = int(match['line'])
        for check in match['flag'].split(','):
            if check.startswith('-W'):
                rule, hint = ('dead-code', None) if 'unused' in check else ('type-errors', None)
            else:
                rule, hint = tidy_rule(check)
            key = (path, line, check)
            if key in seen:
                continue
            seen.add(key)
            if check == 'readability-function-size':
                findings += _size_findings(rows[i + 1 : i + 6], path, line, match['msg'])
                continue
            value = None
            if check == 'readability-function-cognitive-complexity':
                number = COGNITIVE_RE.search(match['msg'])
                value = float(number.group(1)) if number else None
            findings.append(
                Finding(
                    rule=rule,
                    tool='clang-tidy',
                    code=check,
                    file=path,
                    line=line,
                    end_line=line,
                    scope='line',
                    value=value,
                    severity_hint=hint,
                    message=match['msg'],
                )
            )
    return findings


def _size_findings(notes: list[str], path: str, line: int, msg: str) -> list[Finding]:
    """Split a readability-function-size warning into parameters and nesting findings."""
    findings = []
    for note in notes:
        match = SIZE_NOTE_RE.search(note)
        if not match:
            if DIAG_RE.match(note.strip()):
                break
            continue
        if match.group(1):
            findings.append(
                Finding(
                    rule='parameters',
                    tool='clang-tidy',
                    code='readability-function-size',
                    file=path,
                    line=line,
                    scope='line',
                    value=float(match.group(1)),
                    message=f'{msg}: {match.group(1)} parameters',
                )
            )
        else:
            findings.append(
                Finding(
                    rule='nesting',
                    tool='clang-tidy',
                    code='readability-function-size',
                    file=path,
                    line=line,
                    scope='line',
                    value=float(match.group(3)),
                    message=f'{msg}: nesting level {match.group(3)}',
                )
            )
    return findings


FORMAT_RE = re.compile(
    r'^(?P<file>[^:\n]+):(?P<line>\d+):\d+: (?:error|warning): code should be clang-formatted'
)


def run_clang_format(config: dict, files: list[str]) -> list[Finding]:
    """Report lines clang-format would change."""
    style = format_style(config)
    result = run([format_binary(), '--dry-run', '--Werror', f'--style={style}', *files])
    lines: dict[str, set[int]] = {}
    for row in result.stderr.splitlines():
        match = FORMAT_RE.match(row)
        if match:
            lines.setdefault(relative(match['file']), set()).add(int(match['line']))
    findings = []
    for path, numbers in lines.items():
        for start, end in _ranges(sorted(numbers)):
            findings.append(
                Finding(
                    rule='formatting',
                    tool='clang-format',
                    code='clang-format',
                    file=path,
                    line=start,
                    end_line=end,
                    scope='range',
                    message=f'Lines {start}-{end} are not formatted. Run `clang-format -i {path}`.',
                )
            )
    return findings


def _ranges(numbers: list[int]) -> list[tuple[int, int]]:
    """Group sorted line numbers into (start, end) runs."""
    runs: list[tuple[int, int]] = []
    for n in numbers:
        if runs and n <= runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], n)
        else:
            runs.append((n, n))
    return runs


CPPCHECK_RE = re.compile(
    r'^(?P<file>[^:\n]+):(?P<line>\d+):(?P<sev>\w+):(?P<id>[\w-]+):(?P<msg>.*)$'
)


def run_cppcheck(config: dict, files: list[str]) -> list[Finding]:
    """Run cppcheck for suspicious patterns."""
    if not tool_available('cppcheck'):
        return []
    std = config['style']['cpp_std'].replace('c++', 'c++')
    result = run(
        [
            'cppcheck',
            '--enable=warning,style,performance,portability',
            f'--std={std}',
            '--language=c++',
            '--inline-suppr',
            '--quiet',
            '--suppress=missingIncludeSystem',
            '--suppress=missingInclude',
            '--suppress=unusedFunction',
            '--suppress=checkersReport',
            '--template={file}:{line}:{severity}:{id}:{message}',
            *files,
        ]
    )
    findings = []
    for row in result.stderr.splitlines():
        match = CPPCHECK_RE.match(row)
        if not match or match['sev'] == 'information':
            continue
        rule, hint = cppcheck_rule(match['sev'])
        findings.append(
            Finding(
                rule=rule,
                tool='cppcheck',
                code=match['id'],
                file=relative(match['file']),
                line=int(match['line']),
                scope='line',
                severity_hint=hint,
                message=f'{match["msg"]} ({match["sev"]})',
            )
        )
    return findings


def check_conventions(files: list[str]) -> list[Finding]:
    """Team conventions that no tool checks: headers use #pragma once."""
    findings = []
    for path in files:
        if path.endswith(CPP_HEADER_EXT) and '#pragma once' not in Path(path).read_text(
            errors='ignore'
        ):
            findings.append(
                Finding(
                    rule='cpp-conventions',
                    tool='check_cpp_conventions',
                    code='pragma-once',
                    file=path,
                    line=1,
                    scope='file',
                    message='Header does not use `#pragma once` (team convention).',
                )
            )
    return findings


def main() -> None:
    """Run every C++ check on the changed C++ files."""
    config = load_config()
    files = filter_ext(changed_files(), CPP_EXT, config)
    findings: list[Finding] = []
    notes: list[str] = []
    if not files:
        write_findings(findings, 'cpp')
        return
    found, extra, build_dir = build_compile_db(config, files)
    findings += found
    notes += extra
    findings += run_clang_tidy(config, files, build_dir)
    findings += run_clang_format(config, files)
    findings += run_cppcheck(config, files)
    findings += check_conventions(files)
    write_findings(findings, 'cpp')
    write_notes(notes, 'cpp')


if __name__ == '__main__':
    main()
