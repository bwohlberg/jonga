import dataclasses
import functools
import re
import sys

import pytest

import jonga


class A:

    def __init__(self):
        self.a = 0

    def run(self):
        self.step()

    def step(self):
        pass


class B(A):

    def __init__(self):
        super().__init__()

    def step(self):
        super().step()


@dataclasses.dataclass
class Data:
    x: int

    def __post_init__(self):
        self.check()

    def check(self):
        pass


def passthrough(fnc):
    @functools.wraps(fnc)
    def wrapper(*args):
        return fnc(*args)
    return wrapper


class Decorated:

    @passthrough
    def method(self):
        self.other()

    @passthrough
    def other(self):
        pass


@pytest.fixture(autouse=True)
def restore_trace():
    """Ensure that a failing test does not leave tracing enabled."""
    trace = sys.gettrace()
    yield
    sys.settrace(trace)


def tracer(**kwargs):
    """Tracer for this module, with the module name removed from names."""
    return jonga.CallTracer(srcmodflt=f'^{__name__}$',
                            fnmsub=(rf'^{__name__}\.', ''), **kwargs)


def trace(fnc, **kwargs):
    ct = tracer(**kwargs)
    ct.start()
    fnc()
    ct.stop()
    return ct


def edge_colour(graph, src, dst):
    return graph.get_edge(src, dst).attr['color']


def test_calls():
    b = B()
    ct = trace(b.run, srcqnmflt='^[AB]')
    assert ct.calls == {('A.run', 'B.step'): 1, ('B.step', 'A.step'): 1}
    assert ct.fncts == {'A.run': [1, 0], 'B.step': [1, 1], 'A.step': [0, 1]}


def test_inherited_init():
    ct = trace(B, srcqnmflt='^[AB]')
    assert ct.calls == {('B.__init__', 'A.__init__'): 1}


def test_dataclass():
    ct = trace(lambda: Data(1), srcqnmflt='^Data')
    assert ct.calls == {('Data.__init__', 'Data.__post_init__'): 1,
                        ('Data.__post_init__', 'Data.check'): 1}


def test_decorated_method():
    d = Decorated()
    ct = trace(d.method, srcqnmflt='^Decorated')
    assert ct.calls == {('Decorated.method', 'Decorated.method'): 1,
                        ('Decorated.method', 'Decorated.other'): 1,
                        ('Decorated.other', 'Decorated.other'): 1}


def test_closure():
    def outer():
        n = 1

        def inner():
            return n
        return inner()

    ct = trace(outer, srcqnmflt='.*outer')
    prefix = 'test_closure.<locals>.outer'
    assert ct.calls == {(prefix, f'{prefix}.<locals>.inner'): 1}


def test_unfiltered():
    ct = jonga.CallTracer()
    ct.start()
    re.compile(r'^[^\.]*.[^\.]*')
    ct.stop()
    assert ct.calls[f'{__name__}.test_unfiltered', 're.compile'] == 1


def test_str_and_reset():
    ct = trace(B().run, grpflt=r'^[^\.]*')
    assert 'B.step' in str(ct)
    ct.reset()
    assert str(ct) == ''


def test_restart_accumulates():
    b = B()
    ct = tracer(srcqnmflt='^[AB]', grpflt=r'^[^\.]*')
    for _ in range(2):
        ct.start()
        b.run()
        ct.stop()
    assert ct.calls['A.run', 'B.step'] == 2
    assert ct.group == {'A': ['A.run', 'A.step'], 'B': ['B.step']}


def test_previous_trace_restored():
    def previous(frame, event, arg):
        return None

    sys.settrace(previous)
    ct = tracer()
    ct.start()
    ct.start()
    ct.stop()
    restored = sys.gettrace()
    ct.stop()
    unchanged = sys.gettrace()
    sys.settrace(None)
    assert restored is previous
    assert unchanged is previous


def test_no_calling_frame():
    assert jonga.current_module_name(None) == ''
    assert jonga.current_function_name(None) == ('', '')


def test_graph_groups():
    ct = trace(B().run, srcqnmflt='^[AB]', grpflt=r'^[^\.]*')
    g = ct.graph()
    assert set(g.nodes()) == {'A.run', 'B.step', 'A.step'}
    assert {s.name for s in g.subgraphs()} == {'cluster_A', 'cluster_B'}
    assert edge_colour(g, 'A.run', 'B.step') == \
        g.get_node('A.run').attr['fillcolor']


def test_graph_caller_without_group():
    ct = trace(B().run, srcqnmflt='^[AB]', grpflt='^B')
    g = ct.graph()
    assert edge_colour(g, 'A.run', 'B.step') == 'grey'
    assert edge_colour(g, 'B.step', 'A.step') != 'grey'


def test_graph_links():
    ct = trace(B().run, srcqnmflt='^[AB]', lnksub=('^(.*)$', r'\1.html'))
    g = ct.graph()
    assert g.get_node('A.run').attr['href'] == 'A.run.html'


def test_graph_options():
    ct = trace(B().run, srcqnmflt='^[AB]')
    assert 'None' not in ct.graph().to_string()
    g = ct.graph(size='14,12', fntsz=9, fntfm='Arial')
    assert g.graph_attr['size'] == '14,12'
    assert g.get_node('A.run').attr['fontsize'] == '9'
    assert g.get_node('A.run').attr['fontname'] == 'Arial'


def test_context_svg(tmp_path):
    b = B()
    for rmsz in (False, True):
        pth = tmp_path / f'{rmsz}.svg'
        with jonga.ContextCallTracer(tracer(), str(pth), rmsz=rmsz) as cct:
            b.run()
        assert cct.calltracer().calls['A.run', 'B.step'] == 1
        svg = pth.read_text(encoding='utf-8')
        assert 'B.step' in svg
        assert ('<svg width=' in svg) is not rmsz


def test_context_exception(tmp_path):
    pth = tmp_path / 'missing' / 'graph.svg'
    with pytest.raises(ValueError, match='original'):
        with jonga.ContextCallTracer(tracer(), str(pth)):
            raise ValueError('original')
