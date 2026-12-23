"""Back up or restore a stopped NovelStudio storage directory."""
import argparse
import sqlite3
import zipfile
from pathlib import Path
from backend.services.storage_archive import create_backup, restore_backup


def main():
    parser = argparse.ArgumentParser(description='Offline NovelStudio storage backup and restore. Stop the API and worker first.')
    parser.add_argument('action', choices=('backup', 'restore'))
    parser.add_argument('source', type=Path, help='Storage directory for backup, or archive for restore')
    parser.add_argument('destination', type=Path, help='New archive for backup, or new directory for restore')
    args = parser.parse_args()
    try:
        (create_backup if args.action == 'backup' else restore_backup)(args.source, args.destination)
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile, RuntimeError) as exc:
        parser.exit(1, f'Operation failed: {exc}\n')
    print('Operation completed. Keep backups private; they contain novel text and assets.')


if __name__ == '__main__':
    main()
