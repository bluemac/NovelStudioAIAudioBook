"""Storage accounting without following links outside the studio root."""
import os
from pathlib import Path


def measure(root: Path) -> dict:
    categories={}
    for name in ('novels','episodes','cache','reference-snapshots','transcriptions','cast-audio'):
        path=root/name;total=0;files=0;unreadable=0
        if path.is_symlink():
            categories[name]={'bytes':0,'files':0,'unreadable':1};continue
        if path.is_dir():
            def onerror(_):
                nonlocal unreadable
                unreadable+=1
            for current,dirs,names in os.walk(path,followlinks=False,onerror=onerror):
                dirs[:]=[directory for directory in dirs if not (Path(current)/directory).is_symlink()]
                for filename in names:
                    item=Path(current)/filename
                    try:
                        if item.is_symlink(): continue
                        stat=item.stat()
                        if item.is_file(): total+=stat.st_size;files+=1
                    except OSError: unreadable+=1
        categories[name]={'bytes':total,'files':files,'unreadable':unreadable}
    return {'categories':categories,'total_bytes':sum(item['bytes'] for item in categories.values()),
            'note':'Counts listed storage directories only; database and other files are not included.'}
