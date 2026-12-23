/** Reject responses superseded by a newer request or component cleanup. */
export class LatestRequest {
  private generation = 0;
  start(): number { return ++this.generation; }
  invalidate(): void { this.generation++; }
  isCurrent(generation: number): boolean { return generation === this.generation; }
}
