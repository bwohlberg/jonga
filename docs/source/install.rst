Installation
============

The simplest way to install the most recent release of Jonga from
`PyPI <https://pypi.org/project/jonga/>`_ is

::

    pip install jonga


Jonga can also be installed from source, either from the development
version from `GitHub <https://github.com/bwohlberg/jonga>`_, or from
a release source package downloaded from `PyPI
<https://pypi.org/project/jonga/>`_.

To install the development version from `GitHub
<https://github.com/bwohlberg/jonga>`_ do

::

    git clone https://github.com/bwohlberg/jonga.git

followed by

::

   cd jonga
   pip install .

The procedure for installing from a source package downloaded from `PyPI
<https://pypi.org/project/jonga/>`_ is similar.


Jonga can also be installed as a `conda <https://conda.io/docs/>`__ package from the `conda-forge <https://conda-forge.org/>`__ channel

::

   conda install -c conda-forge jonga




Requirements
------------

The requirements are Python 3.11 or greater and `pygraphviz <https://pygraphviz.github.io/>`_.



Optional
^^^^^^^^

Package `matplotlib <http://matplotlib.org>`_ is required to run the
included `Jupyter Notebook <http://jupyter.org/>`_ examples.

Package `pytest <https://github.com/pytest-dev/pytest>`_ is
required to run the tests (``pytest`` in the repository root directory).

Packages `sphinx <http://www.sphinx-doc.org/en/stable>`_,
`sphinx-bootstrap-theme
<http://ryan-roemer.github.io/sphinx-bootstrap-theme/README.html>`_,
and `numpydoc <https://github.com/numpy/numpydoc>`_ are required to
build the documentation (``make html`` in the ``docs`` directory).
