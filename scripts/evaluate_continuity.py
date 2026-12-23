#!/usr/bin/env python3
"""Evaluate a configured local Ollama extractor on two original short chapters.

This reports raw, validated proposals for human review; it does not infer quality
from schema validity. It never contacts a paid provider. Requires an explicit model.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.agents.continuity.extraction import OllamaExtractor, validate_sources

CHAPTERS = [
    'Mira wore a blue cloak. Rowan carried a silver lantern. “The bridge is safe,” Mira said.',
    'The bridge collapsed. Rowan injured his left arm. Mira promised to guard the lantern.',
]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True, help='Installed Ollama model name')
    parser.add_argument('--timeout', type=int, default=60)
    parser.add_argument('--output', type=Path, required=True, help='New output JSON file; existing files are not overwritten')
    args=parser.parse_args()
    if args.output.exists(): parser.error('Output already exists')
    os.environ.update(OLLAMA_MODEL=args.model, OLLAMA_TIMEOUT_SECONDS=str(args.timeout), OLLAMA_URL='http://127.0.0.1:11434')
    extractor=OllamaExtractor()
    results=[]
    for index, text in enumerate(CHAPTERS, 1):
        chapter=SimpleNamespace(number=index,text=text)
        print(f'Evaluating chapter {index} with {args.model}...',flush=True)
        try:
            proposals=extractor.extract(chapter, [])
            validate_sources(proposals,chapter)
            results.append({'chapter':index, 'source_valid':True, 'proposals':proposals.model_dump(mode='json')})
        except Exception as exc:
            results.append({'chapter':index, 'source_valid':False, 'error':f'{type(exc).__name__}: {exc}'})
            break
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x') as output: json.dump({'model':args.model,'fixture':CHAPTERS,'results':results,'note':'Review facts, attribution and omissions manually; source validation alone does not demonstrate correctness.'},output,indent=2)
    print(f'Results written to {args.output}',flush=True)
    return 0 if len(results)==2 and all(row['source_valid'] for row in results) else 1

if __name__ == '__main__': sys.exit(main())
