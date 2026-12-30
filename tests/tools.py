# This file is part of Tryton.  The COPYRIGHT file at the top level of
# this repository contains the full copyright notices and license terms.

from functools import partial

from proteus import Model, Wizard
from trytond.tests.tools import activate_modules


def activate_aeat349_modules(modules):
    """Load the Spanish subdivisions before activating account_es."""
    setup = partial(_activate_with_spanish_subdivisions, sorted(modules))
    return activate_modules('country', setup)


def _activate_with_spanish_subdivisions(modules, config):
    Country = Model.get('country.country', config=config)
    spain = Country(name='Spain', code='ES', code3='ESP')
    spain.subdivisions.new(name='Ceuta', code='ES-CE')
    spain.subdivisions.new(name='Melilla', code='ES-ML')
    spain.subdivisions.new(name='Canarias', code='ES-CN')
    spain.save()

    Module = Model.get('ir.module', config=config)
    records = Module.find([('name', 'in', modules)])
    missing = set(modules) - {record.name for record in records}
    assert not missing, f"Modules not found: {', '.join(sorted(missing))}"
    Module.click(records, 'activate')
    Wizard('ir.module.activate_upgrade', config=config).execute('upgrade')
    # Reload fields added to country and subdivision by the scenario modules.
    Model.reset(config)
