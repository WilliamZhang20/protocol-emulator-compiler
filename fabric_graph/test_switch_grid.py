"""fabric_graph: the switch-grid graph is consistent, and the exhaustive
rounds cover every edge exactly once."""
from fabric_graph import switch_grid as S
from fabric_graph.exhaustive import rounds
from fabric_graph.graph import key


def test_acyclic_and_sizes():
    g = S.build()
    assert g.is_acyclic()
    assert sum(1 for n in g.nodes if n[0] == 'track') == 52
    assert sum(1 for n in g.nodes if n[0] == 'cb') == 48


def test_every_edge_encodes_and_resolves():
    g = S.build()
    for e in g.edges():
        image = g.encode([e])
        assert g.selected(image, e.dst) is e


def test_rounds_cover_each_edge_once():
    g = S.build()
    seen = []
    for fields, tested in rounds(g):
        lows = [lo for lo, _, _ in fields]
        assert len(lows) == len(set(lows))
        seen += [key(e) for e in tested]
    want = sorted(key(e) for e in g.edges() if e.src[0] != 'const')
    assert sorted(seen) == want


def test_fields_fit_the_image():
    g = S.build()
    for n, f in g.nodes.items():
        if f is not None:
            assert f.lo + f.width <= g.image_bits
