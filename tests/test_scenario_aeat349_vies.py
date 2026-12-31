# This file is part of Tryton.  The COPYRIGHT file at the top level of
# this repository contains the full copyright notices and license terms.

import unittest
from decimal import Decimal
from unittest.mock import call, patch

from proteus import Model
from stdnum.eu import vat as eu_vat
from zeep.exceptions import Fault

from trytond.model.exceptions import ValidationError
from trytond.modules.account.tests.tools import create_fiscalyear
from trytond.modules.account_es.tests.tools import (
    create_chart, get_accounts, get_tax)
from trytond.modules.account_invoice.exceptions import InvoiceValidationError
from trytond.modules.account_invoice.tests.tools import (
    set_fiscalyear_invoice_sequences)
from trytond.modules.aeat_349.tests.tools import activate_aeat349_modules
from trytond.modules.company.tests.tools import create_company
from trytond.modules.party.exceptions import VIESUnavailable
from trytond.tests.test_tryton import TEST_NETWORK, drop_db


class VIESScenarioTestCase(unittest.TestCase):
    def test_customer_invoice_vies(self):
        "Check VIES when validating or posting an intra-Community sale."
        drop_db()
        self.addCleanup(drop_db)
        activate_aeat349_modules([
                'aeat_349', 'account_es', 'account_code_digits'])
        create_company(currency='EUR')
        create_chart()
        fiscalyear = set_fiscalyear_invoice_sequences(create_fiscalyear())
        fiscalyear.click('create_period')
        revenue = get_accounts()['revenue']

        Invoice = Model.get('account.invoice')
        Party = Model.get('party.party')
        domestic_vat = 'ES00000000T'
        belgian_vat = 'BE0897290877'  # Published VAT number of B2CK.
        customer = Party(name='Customer')
        for number in [domestic_vat, belgian_vat]:
            customer.identifiers.new(type='eu_vat', code=number)
        customer.save()
        identifiers = {
            identifier.code_compact: identifier
            for identifier in customer.identifiers}

        for key, tax_code, button, state in [
                ('E', 'iva_IO', 'validate_invoice', 'validated'),
                ('S', 'iva_IO_serv', 'post', 'posted'),
                ]:
            with self.subTest(key=key, button=button):
                invoice = Invoice(type='out', party=customer)
                invoice.party_tax_identifier = identifiers[domestic_vat]
                line = invoice.lines.new()
                line.account = revenue
                line.quantity = 1
                line.unit_price = Decimal('100')
                line.taxes.append(get_tax(tax_code))
                invoice.save()
                line, = invoice.lines
                self.assertEqual(line.aeat349_operation_key.operation_key, key)

                with patch.object(eu_vat, 'check_vies') as check_vies:
                    with self.assertRaisesRegex(
                            ValidationError, f'AEAT 349 key {key}'):
                        invoice.click(button)
                    check_vies.assert_not_called()

                invoice.party_tax_identifier = identifiers[belgian_vat]
                with patch.object(eu_vat, 'check_vies',
                        wraps=eu_vat.check_vies) as check_vies:
                    if not TEST_NETWORK:
                        check_vies.return_value = {'valid': False}
                        with self.assertRaisesRegex(
                                InvoiceValidationError, belgian_vat):
                            invoice.click(button)
                        check_vies.assert_called_once_with(belgian_vat)
                        self.assertEqual(invoice.state, 'draft')

                        check_vies.side_effect = Fault('MS_MAX_CONCURRENT_REQ')
                        with self.assertRaisesRegex(
                                VIESUnavailable, 'MS_MAX_CONCURRENT_REQ'):
                            invoice.click(button)
                        self.assertEqual(invoice.state, 'draft')

                        check_vies.reset_mock(side_effect=True)
                        check_vies.return_value = {'valid': True}

                    try:
                        invoice.click(button)
                    except VIESUnavailable as exc:
                        if not TEST_NETWORK:
                            raise
                        self.skipTest(str(exc))
                    # Proteus may retry posting to acquire accounting locks.
                    check_vies.assert_called()
                    for lookup in check_vies.call_args_list:
                        self.assertEqual(lookup, call(belgian_vat))
                self.assertEqual(invoice.state, state)
