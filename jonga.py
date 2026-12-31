# Copyright (C) 2017-2018,2024 by Brendt Wohlberg <brendt@ieee.org>
# All rights reserved. GPLv2+ License.

"""Call tracing for class method inheritance documentation"""

import inspect
import os
import re
import sys
from collections import Counter, defaultdict
from functools import partial
from types import FunctionType

import pygraphviz as pgv


__version__ = '0.0.5b1'
__author__ = """Brendt Wohlberg <brendt@ieee.org>"""


# Functions typically called at unpredictable times by the garbage collector
# (object finalisers and weak reference callbacks), which are never recorded
_IGNORED_FUNCTIONS = frozenset(('__del__', '_remove', '_removeHandlerRef'))



def _is_running(fnc, frame):
    """
    Determine whether a function is the one being run in a stack frame.

    Parameters
    ----------
    fnc : function reference
      A function reference
    frame : stack frame
      Stack frame obtained via trace or inspect

    Returns
    -------
    running : bool
      True if the function is being run in the frame
    """

    code = frame.f_code
    if fnc.__code__ is not code:
        return False
    # Functions constructed by the same decorator share a code object, but
    # differ in the values of their closure variables
    f_locals = frame.f_locals
    for name, cell in zip(code.co_freevars, fnc.__closure__ or ()):
        try:
            value = cell.cell_contents
        except ValueError:
            # Cell is empty
            continue
        if name not in f_locals or f_locals[name] is not value:
            return False
    return True



def _find_method(frame):
    """
    Find the method being run in a stack frame by searching the class
    of the first argument.

    Parameters
    ----------
    frame : stack frame
      Stack frame obtained via trace or inspect

    Returns
    -------
    fnc : function reference or None
      Currently running method, or None if it could not be found
    """

    code = frame.f_code
    if code.co_argcount > 0:
        arg = frame.f_locals.get(code.co_varnames[0])
    elif code.co_flags & inspect.CO_VARARGS:
        # Decorator wrapper functions often only have a *args parameter,
        # the name of which follows those of any keyword-only parameters
        args = frame.f_locals.get(code.co_varnames[code.co_kwonlyargcount])
        if not args:
            return None
        arg = args[0]
    else:
        return None
    cls = arg if issubclass(type(arg), type) else type(arg)
    for base in type.__dict__['__mro__'].__get__(cls):
        for attr in tuple(vars(base).values()):
            # Class and static methods wrap the underlying function
            if isinstance(attr, (classmethod, staticmethod)):
                attr = attr.__func__
            elif isinstance(attr, property):
                attr = attr.fget
            if isinstance(attr, FunctionType) and _is_running(attr, frame):
                return attr
    return None



def current_module_name(frame):
    """
    Get name of module of currently running function from inspect/trace
    stack frame.

    Parameters
    ----------
    frame : stack frame or None
      Stack frame obtained via trace or inspect

    Returns
    -------
    modname : string
      Currently running function module name, or an empty string if it
      is not available
    """

    if frame is None:
        return ''
    return frame.f_globals.get('__name__') or ''



def current_function_name(frame):
    """
    Get module and qualified name of currently running function from
    inspect/trace stack frame.

    Parameters
    ----------
    frame : stack frame or None
      Stack frame obtained via trace or inspect

    Returns
    -------
    modname : string
      Name of the module in which the function is defined
    qname : string
      The qualified name of the function (the fully qualified name without
      the module prefix), or an empty string if there is no function to
      be recorded
    """

    modname = current_module_name(frame)
    if frame is None or frame.f_code.co_name in _IGNORED_FUNCTIONS:
        return modname, ''

    qname = frame.f_code.co_qualname
    # The name in the code object is that given where the function was
    # defined. It is not useful for methods constructed within some other
    # function (e.g. by a decorator, or by dataclass or namedtuple), for
    # which the function object usually has a more meaningful name.
    if '<' in qname:
        fnc = _find_method(frame)
        if fnc is not None:
            return fnc.__module__ or modname, fnc.__qualname__
    return modname, qname



class CallTracer:
    """
    Manage construction of a call graph for methods within a class hierarchy.
    """

    def __init__(self, srcmodflt=None, dstmodflt=None, srcqnmflt=None,
                 dstqnmflt=None, fnmsub=None, grpflt=None, lnksub=None):
        """
        Parameters
        ----------
        srcmodflt : None or regex string, optional (default None)
          A regex for call filtering based on calling function module. A
          function call is only recorded if the regex matches the name of
          the calling function module. If None, filtering is disabled.
        dstmodflt : None or regex string, optional (default None)
          A regex for call filtering based on caller function. A
          function call is only recorded if the regex matches the name of
          the called function module. If None, filtering is disabled.
        srcqnmflt : None or regex string, optional (default None)
          A regex for call filtering based on calling function qname. A
          function call is only recorded if the regex matches the name of
          the calling function. If None, filtering is disabled.
        dstqnmflt : None or regex string, optional (default None)
          A regex for call filtering based on caller function qname. A
          function call is only recorded if the regex matches the name of
          the called function. If None, filtering is disabled.
        fnmsub : None or tuple of two regex strings, optional (default None)
          A tuple of match and replace regex strings for computing graph node
          names from function qnames. If None, node names are function qnames.
        grpflt : None or regex string, optional (default None)
          A regex string for extracting part of the function fqname as a
          group name. If None, groups are not defined.
        lnksub : None or tuple of two regex strings, optional (default None)
          A tuple of match and replace regex strings for computing node href
          attributes from node names. If None, href attributes are not defined.
        """

        # Regexes for caller and called function module filtering
        if srcmodflt is None:
            srcmodflt = '.*'
        if dstmodflt is None:
            dstmodflt = srcmodflt
        self.srcmodflt = re.compile(srcmodflt)
        self.dstmodflt = re.compile(dstmodflt)

        # Regexes for caller and called function qname filtering
        if srcqnmflt is None:
            srcqnmflt = '.*'
        if dstqnmflt is None:
            dstqnmflt = srcqnmflt
        self.srcqnmflt = re.compile(srcqnmflt)
        self.dstqnmflt = re.compile(dstqnmflt)

        # Regex pair for function name replacement
        self.fnmsub = fnmsub
        # Regex for constructing function grouping string
        self.grpflt = None if grpflt is None else re.compile(grpflt)
        # Regex for link target construction
        self.lnksub = lnksub

        # Trace function to be restored when tracing is stopped
        self._active = False
        self._prevtrace = None

        # Initialise dicts for recording call information
        self.reset()


    def reset(self):
        """
        Reset record of called functions, deleting all accumulated call
        information.
        """

        # Dict associating function name with list containing counts
        # of occurrences in caller and called roles
        self.fncts = defaultdict(lambda: [0, 0])
        # Counts of calls for each tuple of (caller, called) function names
        self.calls = Counter()
        # Dict associating group match string with corresponding functions
        self.group = {}


    def _trace(self, frame, event, arg):
        """
        Build a record of called functions using the trace mechanism.
        """

        # Return if this is not a function call
        if event != 'call':
            return

        # Filter calling and called functions by module names
        src_mod = current_module_name(frame.f_back)
        dst_mod = current_module_name(frame)

        # Avoid tracing the tracer (specifically, call from
        # ContextCallTracer.__exit__ to CallTracer.stop)
        if __name__ in (src_mod, dst_mod):
            return

        # Apply source and destination module filters
        if not self.srcmodflt.match(src_mod):
            return
        if not self.dstmodflt.match(dst_mod):
            return

        # Get calling and called function names
        src_mod, src_name = current_function_name(frame.f_back)
        dst_mod, dst_name = current_function_name(frame)

        # Only record calls for which both functions are known
        if not src_name or not dst_name:
            return

        # Filter calling and called functions by qnames
        if not self.srcqnmflt.match(src_name):
            return
        if not self.dstqnmflt.match(dst_name):
            return

        # Get calling and called function full names
        src_name = f'{src_mod}.{src_name}'
        dst_name = f'{dst_mod}.{dst_name}'

        # Modify full function names if necessary
        if self.fnmsub is not None:
            src_name = re.sub(self.fnmsub[0], self.fnmsub[1], src_name)
            dst_name = re.sub(self.fnmsub[0], self.fnmsub[1], dst_name)

        # Update calling function, called function, and call counts
        self.fncts[src_name][0] += 1
        self.fncts[dst_name][1] += 1
        self.calls[src_name, dst_name] += 1


    def start(self):
        """
        Start tracing. Any trace function that is already active (e.g. that
        of a debugger or coverage tool) is suspended until :meth:`stop` is
        called.
        """

        if not self._active:
            self._prevtrace = sys.gettrace()
            self._active = True
        sys.settrace(self._trace)


    def stop(self):
        """Stop tracing, restoring any previously active trace function."""

        # Stop tracing
        if self._active:
            sys.settrace(self._prevtrace)
            self._active = False
            self._prevtrace = None

        # Build group structure if group filter is defined. It is rebuilt
        # from scratch since calls accumulate if tracing is restarted.
        self.group = {}
        if self.grpflt is not None:
            for fnc in self.fncts:
                m = self.grpflt.search(fnc)
                if m is not None:
                    self.group.setdefault(m.group(0), []).append(fnc)



    @staticmethod
    def _clrgen(n, h0, hr):
        """Default colour generating function.

        Parameters
        ----------

        n : int
          Number of colours to generate
        h0 : float
          Initial H value in HSV colour specification
        hr : float
          Size of H value range to use for colour generation
          (final H value is h0 + hr)

        Returns
        -------
        clst : list of strings
          List of HSV format colour specification strings
        """

        n0 = n if n == 1 else n-1
        return [f'{h0 + hr*hi/n0:f},{0.35:f},{0.85:f}' for hi in range(n)]


    def graph(self, fnm=None, size=None, fntsz=None, fntfm=None, clrgen=None,
              rmsz=False, prog='dot'):
        """
        Construct call graph.

        Parameters
        ----------
        fnm : None or string, optional (default None)
          Filename of graph file to be written. File type is determined
          by the file extensions (e.g. dot for 'graph.dot' and SVG for
          'graph.svg'). If None, a file is not written.
        size : string or None, optional (default None)
          Graph image size specification string.
        fntsz : int or None, optional (default None)
          Font size for text.
        fntfm : string or None, optional (default None)
          Font family specification string.
        clrgen : function or None, optional (default None)
          Function to call to generate the group colours. This function
          should take an integer specifying the number of groups as an
          argument and return a list of graphviz-compatible colour
          specification strings.
        rmsz : bool, optional (default False)
          If True, remove the width and height specifications from an
          SVG format output file so that the size scales properly when
          viewed in a web browser
        prog : string, optional (default 'dot')
          Name of graphviz layout program to use.

        Returns
        -------
        pgr : pygraphviz.AGraph
          Call graph of traced function calls
        """

        # Default colour generation function
        if clrgen is None:
            clrgen = partial(self._clrgen, h0=0.330, hr=0.825)

        # Generate color list
        clrlst = clrgen(len(self.group))

        # Options that are not specified must be omitted since pygraphviz
        # would convert None to a string
        font = {}
        if fntsz is not None:
            font['fontsize'] = fntsz
        if fntfm is not None:
            font['fontname'] = fntfm
        gattr = dict(font)
        if size is not None:
            gattr['size'] = size

        # Initialise a pygraphviz graph
        g = pgv.AGraph(strict=False, directed=True, landscape=False,
                       rankdir='LR', newrank=True, ratio='compress',
                       color='black', bgcolor='#ffffff00', **gattr)
        # Set graph attributes
        g.node_attr.update(penwidth=0.25, shape='box', style='rounded,filled')

        # Iterate over functions adding them as graph nodes
        for fnc, (_, ncalled) in self.fncts.items():
            g.add_node(fnc, **font)
            # If lnksub regex pair is provided, compute an href link
            # target from the node name and add it as an attribute to
            # the node
            if self.lnksub is not None:
                lnktgt = re.sub(self.lnksub[0], self.lnksub[1], fnc)
                g.get_node(fnc).attr.update(href=lnktgt, target="_top")
            # If function has no calls to it, set its rank to "source"
            if ncalled == 0:
                g.get_node(fnc).attr.update(rank='source')

        # If groups defined, construct a subgraph for each and add the
        # nodes in each group to the corresponding subgraph
        fncclr = {}
        for clr, (grp, members) in zip(clrlst, sorted(self.group.items())):
            g.add_subgraph(members, name=f'cluster_{grp}', label=grp,
                           penwidth=2, style='dotted', pencolor=clr)
            # Set common group colour for nodes in current group
            for fnc in members:
                fncclr[fnc] = clr
                g.get_node(fnc).attr.update(fillcolor=clr)

        # Iterate over function calls, adding each as an edge
        for src, dst in self.calls:
            # Set edge colour according to group of calling function, or
            # to a standard colour if it is not a member of a group
            if src in fncclr:
                g.add_edge(src, dst, penwidth=2, color=fncclr[src])
            else:
                g.add_edge(src, dst, color='grey')

        # Call layout program
        g.layout(prog=prog)

        # Write graph file if filename provided
        if fnm is not None:
            ext = os.path.splitext(fnm)[1]
            if ext == '.dot':
                g.write(fnm)
            elif ext == '.svg' and rmsz:
                img = g.draw(format='svg').decode('utf-8')
                img = re.sub(r'\n<svg width="[^"]*" height="[^"]*"',
                             r'\n<svg', img, count=1)
                with open(fnm, 'w', encoding='utf-8') as fd:
                    fd.write(img)
            else:
                g.draw(fnm)

        # Return graph object
        return g


    def __str__(self):
        """Get string representation."""

        s = ''
        for fnc, (ncaller, ncalled) in self.fncts.items():
            s += f'{fnc:<40}   {ncaller:2d}  {ncalled:2d}\n'
        for (src, dst), count in self.calls.items():
            s += f'{src:<35}  ->  {dst:<35}  {count:2d}\n'
        for grp, members in self.group.items():
            s += f'{grp}\n    ' + ''.join(f'{fnc}  ' for fnc in members) + '\n'
        return s




class ContextCallTracer:
    """
    A wrapper class for :class:`CallTracer` that enables its use as a
    context manager. At the end of the context a call graph image is
    generated and written to a path specified in the initialiser.
    """

    def __init__(self, ct, pth=None, **kwargs):
        """
        Parameters
        ----------
        ct : class:`CallTracer` object
          Specify the call tracer object to be used as a context manager.
        pth : string or None, optional (default None)
          Specify the path of the graph image file to be written by
          :meth:`CallTracer.graph` at the end of the context. A graph is
          not generated if it is ``None``.
        **kwargs
          Keyword arguments for :meth:`CallTracer.graph`
        """

        self.ct = ct
        self.pth = pth
        self.kwargs = kwargs


    def __enter__(self):
        """
        Reset and start call tracer and return this ContextCallTracer
        instance.
        """

        self.ct.reset()
        self.ct.start()
        return self


    def __exit__(self, extype, value, traceback):
        """
        Stop the call tracer and, if no exception was raised within the
        'with' block, generate the call graph. Exceptions are propagated.
        """

        self.ct.stop()
        if extype is None and self.pth is not None:
            self.ct.graph(self.pth, **self.kwargs)
        return False


    def calltracer(self):
        """
        Return the call tracer object associated with this ContextCallTracer
        instance.
        """

        return self.ct
