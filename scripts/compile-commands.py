#!/usr/bin/env python3
#
# Copyright 2025 Budapest University of Technology and Economics
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Write the run-cir2c.sh commands that translate the units of a compile_commands.json.

Each unit keeps the preprocessor flags of its build: -I -isystem -iquote -idirafter -include
-D -U and -std. Response files (@FILE) are expanded, paths are made absolute against the
entry's directory, and CMake's configure-time probes and repeated files are skipped.

  --per-tu DIR   one C file per unit, with --tu-part, and its CIR next to it (README 5.6)
  --merge OUT.c  the CIR of each unit (--emit-cir), then one --merge cir of all of them;
                 the merged CIR is written to OUT.cir

Arguments after -- are given to each run-cir2c.sh call. The output is a shell script.
"""

import argparse
import json
import os
import re
import shlex
import sys

PATH_SEP = {'-I', '-isystem', '-iquote', '-idirafter', '-include'}
PATH_JOINED = ('-isystem', '-iquote', '-idirafter', '-I')
MACRO = ('-D', '-U')
RUN_CIR2C = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'run-cir2c.sh')


def expand(argv, cwd, depth=0):
    out = []
    for a in argv:
        if a.startswith('@') and depth < 8:
            p = os.path.join(cwd, a[1:])
            if os.path.isfile(p):
                with open(p) as f:
                    out += expand(shlex.split(f.read()), cwd, depth + 1)
                continue
        out.append(a)
    return out


def preprocessor_flags(argv, cwd):
    """The flags of argv (argv[0] is the compiler) that change what the compiler sees, and -std."""
    absp = lambda p: os.path.normpath(os.path.join(cwd, p))
    flags, std, i = [], None, 1
    while i < len(argv):
        a = argv[i]
        nxt = argv[i + 1] if i + 1 < len(argv) else None
        if a in PATH_SEP and nxt is not None:
            flags += [a + absp(nxt)] if a == '-I' else [a, absp(nxt)]
            i += 1
        elif a in MACRO and nxt is not None:
            flags.append(a + nxt)
            i += 1
        elif a.startswith('-std='):
            std = a[len('-std='):]
        elif a.startswith(MACRO):
            flags.append(a)
        elif a.startswith(PATH_JOINED):
            flag = next(f for f in PATH_JOINED if a.startswith(f))
            flags.append(flag + absp(a[len(flag):]))
        i += 1
    return flags, std


def units(db, select):
    seen = set()
    for e in db:
        cwd = e['directory']
        f = os.path.normpath(os.path.join(cwd, e['file']))
        if '/CMakeFiles/' in f or '/CMakeFiles/' in cwd or f in seen:
            continue
        if select and not any(re.search(r, f) for r in select):
            continue
        seen.add(f)
        argv = e['arguments'] if 'arguments' in e else shlex.split(e['command'])
        yield f, *preprocessor_flags(expand(argv, cwd), cwd)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('db', help='compile_commands.json')
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--per-tu', metavar='DIR')
    mode.add_argument('--merge', metavar='OUT.c')
    ap.add_argument('--select', metavar='REGEX', action='append', default=[],
                    help='keep only the units whose path matches (repeatable); the log does not say '
                         'which units are linked together')
    ap.add_argument('--std', help='standard for every unit (default: the -std of each unit)')
    ap.add_argument('--drop-ndebug', action='store_true', help='drop -DNDEBUG, so that the asserts stay')
    ap.add_argument('--run-cir2c', default=RUN_CIR2C)
    argv = sys.argv[1:]
    cut = argv.index('--') if '--' in argv else len(argv)
    a = ap.parse_args(argv[:cut])
    extra = argv[cut + 1:]

    with open(a.db) as f:
        tus = list(units(json.load(f), a.select))
    if not tus:
        sys.exit('no unit selected')
    out_dir = a.per_tu or os.path.splitext(a.merge)[0] + '.tus'
    name = lambda f: os.path.join(out_dir, re.sub(r'[^A-Za-z0-9_.]', '_', f.lstrip('/')))

    print('#!/bin/sh')
    print('set -e')
    print(shlex.join(['mkdir', '-p', out_dir]))
    for f, flags, std in tus:
        if a.drop_ndebug:
            flags = [x for x in flags if x != '-DNDEBUG']
        cmd = [a.run_cir2c]
        if a.std or std:
            cmd += ['--std', a.std or std]
        cmd += extra
        for x in flags:
            cmd += ['--cflag', x]
        if a.per_tu:
            cmd += ['--tu-part', '--mlir', name(f) + '.cir', f, name(f) + '.c']
        else:
            cmd += ['--emit-cir', f, name(f) + '.cir']
        print(shlex.join(cmd))
    if a.merge:
        cirs = [name(f) + '.cir' for f, _, _ in tus]
        print(shlex.join([a.run_cir2c] + extra + ['--merge', 'cir', '--mlir', os.path.splitext(a.merge)[0] + '.cir']
                         + cirs + [a.merge]))


if __name__ == '__main__':
    main()
