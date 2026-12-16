#!/bin/sh
set -eu
cd /tests
unset PYTHONPATH PYTHONHOME PYTEST_ADDOPTS PYTEST_PLUGINS
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
exec /usr/local/bin/python -I -B /opt/controller/grade.py
