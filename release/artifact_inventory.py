"""Inspect a frozen source export without changing the fingerprint algorithm."""
import argparse
import json
import os
import stat
from pathlib import Path
from source_fingerprint import compute_fingerprint, EXCLUDED_DIR_NAMES


def inspect_frozen(root):
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError('frozen root must be a real directory')
    for folder, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(folder) / name
            mode = path.lstat().st_mode
            relative = path.relative_to(root).as_posix()
            if name in EXCLUDED_DIR_NAMES or name.endswith(('.pyc', '.pyo')):
                raise ValueError(f'generated/excluded entry in frozen source: {relative}')
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError(f'non-regular entry in frozen source: {relative}')
            if relative == 'release/evidence' or relative.startswith('release/evidence/'):
                raise ValueError('release evidence must be stored separately from frozen source')
            if stat.S_ISREG(mode):
                with path.open('rb') as f:
                    magic = f.read(4)
                if magic.startswith(b'\x7fELF') or name.endswith(('.so', '.dll', '.exe', '.o', '.a', '.class')):
                    raise ValueError(f'unexpected compiled binary: {relative}')
    result = compute_fingerprint(root, with_files=True)
    # No additional exclusions are accepted in frozen mode.
    count = sum(len(files) for _, _, files in os.walk(root))
    if count != result['fileCount']:
        raise ValueError('physical file inventory differs from source inventory')
    result['physicalFileCount'] = count
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root')
    args = parser.parse_args()
    print(json.dumps(inspect_frozen(args.root), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
