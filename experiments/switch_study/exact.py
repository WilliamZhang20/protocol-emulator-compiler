"""Exact routability of one placed problem on a routing graph (SAT, yices).
Nets must reach all their sinks from their source; a 'track'/'direct'/'ipin'
node carries at most one net. Reachability is bounded: R[n][v][k] = v
reached by net n within k graph steps (k <= K). UNSAT = no routing whose
every source->sink path has at most K graph steps (a wire hop and its
selector are one step each... the bound is on nodes, see `steps`)."""
import subprocess, itertools, tempfile, os

YICES = __import__('os').environ.get('YICES', 'yices-sat')   # OSS CAD Suite's yices-sat


def exact(rrg, nets, K=12, timeout=600, model=False):
    cap = lambda v: v[0] in ('track', 'direct', 'ipin')
    var = {}
    clauses = []

    def V(*key):
        if key not in var:
            var[key] = len(var) + 1
        return var[key]

    # Only nodes that can matter: forward-reachable from the source and
    # backward-reachable from a sink, within K.
    def fwd(src):
        seen = {src: 0}; front = [src]
        for k in range(1, K + 1):
            nxt = []
            for a in front:
                for b, _ in rrg.out.get(a, []):
                    if b not in seen:
                        seen[b] = k; nxt.append(b)
            front = nxt
        return seen

    used_by = {}
    for i, n in enumerate(nets):
        src = n['source']
        reach = fwd(src)
        for s in n['sinks']:
            if s not in reach:
                return False, f'{n["name"]}: sink {s} beyond {K} steps of its source'
        nodes = set(reach)
        # R[i][v][k]
        for v in nodes:
            for k in range(K + 1):
                if k < reach[v]:
                    clauses.append([-V('R', i, v, k)])
                    continue
                if k == 0:
                    if v != src:
                        clauses.append([-V('R', i, v, 0)])
                    continue
                clauses.append([-V('R', i, v, k - 1), V('R', i, v, k)])     # reached stays reached
                preds = [p for p, _ in rrg.into.get(v, []) if p in nodes and reach[p] <= k - 1]
                clauses.append([-V('R', i, v, k), V('R', i, v, k - 1)] + [V('R', i, p, k - 1) for p in preds])
        clauses.append([V('R', i, src, 0)])
        for s in n['sinks']:
            clauses.append([V('R', i, s, K)])
        for v in nodes:
            if cap(v) and v != src:
                used_by.setdefault(v, []).append(V('R', i, v, K))
    for v, lits in used_by.items():
        for a, b in itertools.combinations(lits, 2):
            clauses.append([-a, -b])
    with tempfile.NamedTemporaryFile('w', suffix='.cnf', delete=False) as f:
        f.write(f'p cnf {len(var)} {len(clauses)}\n')
        for c in clauses:
            f.write(' '.join(map(str, c)) + ' 0\n')
        path = f.name
    try:
        result = subprocess.run([YICES] + (['-m'] if model else []) + [path], capture_output=True, text=True, timeout=timeout)
        out = result.stdout
    except subprocess.TimeoutExpired:
        return None, 'timeout'
    except OSError as e:
        return None, f'solver unavailable: {e}'
    finally:
        os.unlink(path)
    status = next((line.strip() for line in out.splitlines() if line.strip() in ('sat', 'unsat')), None)
    if status == 'unsat':
        return False, f'UNSAT ({len(var)} vars, {len(clauses)} clauses)'
    if status == 'sat':
        if not model:
            return True, f'SAT ({len(var)} vars)'
        true = {int(x) for x in out.split() if x.lstrip('-').isdigit() and int(x) > 0}
        trees = {}
        for i, n in enumerate(nets):
            first = {}
            for (tag, j, v, k), x in var.items():
                if tag == 'R' and j == i and x in true:
                    first[v] = min(first.get(v, K + 1), k)
            edges = []
            for v, k in first.items():
                if v == n['source']:
                    continue
                p = next(p for p, _ in rrg.into[v] if first.get(p, K + 1) <= k - 1)
                edges.append((p, v))
            # keep only what leads to a sink
            keep, par = set(), {b: a for a, b in edges}
            for s in n['sinks']:
                x = s
                while x in par and x not in keep:
                    keep.add(x); x = par[x]
            trees[n['name']] = [(par[b], b) for b in keep]
        return True, {'trees': trees, 'x': {}, 'iterations': 0}
    return None, f'solver returned no result (exit {result.returncode}): {(result.stderr or out)[:200]}'
