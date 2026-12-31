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


# Coverage tools cannot monitor code that is run by a trace function, so the
# following tests call the relevant functions directly, without tracing.

def name_here():
    """Name of the calling function, as determined by jonga."""
    return jonga.current_function_name(sys._getframe(1))


def named(fnc):
    @functools.wraps(fnc)
    def wrapper(*args, key=None):
        return name_here(), fnc(*args)
    return wrapper


def self_named(fnc):
    @functools.wraps(fnc)
    def wrapper(self):
        return name_here(), fnc(self)
    return wrapper


def make_method(empty):
    """Construct a method with an optionally empty closure cell."""
    def method(self):
        if self is None:
            return value
        return name_here()
    if not empty:
        value = 1
    return method


class Names:

    def plain(self):
        return name_here()

    @named
    def first(self):
        return name_here()

    @named
    def second(self):
        return name_here()

    @self_named
    def third(self):
        return name_here()

    @classmethod
    @named
    def cmethod(cls):
        return name_here()

    @staticmethod
    @named
    def smethod(obj):
        return name_here()

    @property
    @self_named
    def prop(self):
        return name_here()

    empty = make_method(True)
    filled = make_method(False)

    def __del__(self):
        names.append(name_here())


class SubNames(Names):
    pass


names = []


@pytest.mark.parametrize('cls', [Names, SubNames])
def test_method_names(cls):
    obj = cls()
    assert obj.plain() == (__name__, 'Names.plain')
    # Both the wrapper and the wrapped function have the same name
    for mth in ('first', 'second'):
        assert getattr(obj, mth)() == ((__name__, f'Names.{mth}'),) * 2
    assert obj.third() == ((__name__, 'Names.third'),) * 2
    assert cls.cmethod() == ((__name__, 'Names.cmethod'),) * 2
    assert cls.smethod(obj) == ((__name__, 'Names.smethod'),) * 2
    assert obj.prop == ((__name__, 'Names.prop'),) * 2


def test_empty_closure_cell():
    prefix = 'make_method.<locals>.method'
    assert Names().empty() == (__name__, prefix)
    assert Names().filled() == (__name__, prefix)


def test_function_names():
    @named
    def fnc(*args):
        return name_here()

    local = 'test_function_names.<locals>.fnc'
    # The wrapper is not a method, so cannot be found via its arguments
    for args in ((), (1,)):
        assert fnc(*args) == ((__name__, 'named.<locals>.wrapper'),
                              (__name__, local))
    assert (lambda: name_here())() == \
        (__name__, 'test_function_names.<locals>.<lambda>')


def test_finaliser_ignored():
    names.clear()
    obj = Names()
    del obj
    assert names == [(__name__, '')]


class Direct:
    """Pass the frame of a method call directly to the trace function."""

    def __init__(self, ct, event='call'):
        self.ct = ct
        self.event = event

    def outer(self):
        self.inner()

    def inner(self):
        assert self.ct._trace(sys._getframe(), self.event, None) is None


def test_trace_function():
    ct = tracer()
    d = Direct(ct)
    d.outer()
    d.outer()
    assert ct.calls == {('Direct.outer', 'Direct.inner'): 2}
    assert ct.fncts == {'Direct.outer': [2, 0], 'Direct.inner': [0, 2]}


def test_trace_function_unmodified_names():
    ct = jonga.CallTracer()
    Direct(ct).outer()
    assert ct.calls == {(f'{__name__}.Direct.outer',
                         f'{__name__}.Direct.inner'): 1}


@pytest.mark.parametrize('filters', [
    {'srcmodflt': '^other'}, {'srcmodflt': '.*', 'dstmodflt': '^other'},
    {'srcqnmflt': '^Other'}, {'srcqnmflt': '.*', 'dstqnmflt': '^Other'}])
def test_trace_function_filters(filters):
    ct = jonga.CallTracer(**filters)
    Direct(ct).outer()
    assert not ct.calls and not ct.fncts


def test_trace_function_ignored():
    # Only function calls are recorded
    ct = jonga.CallTracer()
    Direct(ct, event='return').outer()
    assert not ct.calls

    # Finalisers are not recorded
    class Final(Direct):
        def __del__(self):
            self.inner()

    obj = Final(ct)
    del obj
    assert not ct.calls


def test_trace_function_skips_jonga(monkeypatch):
    ct = jonga.CallTracer()
    monkeypatch.setattr(jonga, '__name__', __name__)
    Direct(ct).outer()
    assert not ct.calls


def test_graph_dot(tmp_path):
    pth = tmp_path / 'graph.dot'
    trace(B().run, srcqnmflt='^[AB]').graph(str(pth))
    assert '"A.run" -> "B.step"' in pth.read_text(encoding='utf-8')


def test_graph_colours():
    ct = trace(B().run, srcqnmflt='^[AB]', grpflt=r'^[^\.]*')
    g = ct.graph(clrgen=lambda n: ['red', 'blue'][:n])
    assert g.get_node('A.run').attr['fillcolor'] == 'red'
    assert g.get_node('B.step').attr['fillcolor'] == 'blue'
