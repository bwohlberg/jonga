# Sphinx configuration file
# See https://www.sphinx-doc.org/en/master/usage/configuration.html

import sys
from pathlib import Path

import sphinx_bootstrap_theme

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from jonga import __version__


# -- General configuration ------------------------------------------------

project = 'Jonga'
author = 'Brendt Wohlberg'
copyright = '2017-2026, Brendt Wohlberg'
version = release = __version__

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.autosummary',
    'sphinx.ext.intersphinx',
    'sphinx.ext.viewcode',
    'numpydoc',
]

exclude_patterns = ['tmp', '*.tmp.*', '*.tmp']
add_module_names = False
pygments_style = 'sphinx'

autoclass_content = 'both'
autodoc_member_order = 'bysource'
numpydoc_show_class_members = False
intersphinx_mapping = {'python': ('https://docs.python.org/3/', None)}


# -- Options for HTML output ----------------------------------------------

html_theme = 'bootstrap'
html_theme_path = sphinx_bootstrap_theme.get_html_theme_path()
html_theme_options = {'source_link_position': None}
html_static_path = ['_static']
html_css_files = ['custom.css']


# -- Options for other output formats -------------------------------------

latex_documents = [
    ('index', 'jonga.tex', 'Jonga Documentation', author, 'manual'),
]
man_pages = [('index', 'jonga', 'Jonga Documentation', [author], 1)]
texinfo_documents = [
    ('index', 'Jonga', 'Jonga Documentation', author, 'Jonga',
     'Python function call graph visualization', 'Miscellaneous'),
]
