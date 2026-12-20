from decimal import Decimal

from django.test import TestCase

from apps.memberships.models import Tariff, TariffNotConfigured
from apps.memberships.tariffs import catalogue_fee, membership_fee
from apps.repertoire.iswc import billing_enabled


class TariffTests(TestCase):
    def test_membership_fees(self):
        for cat, first, renew in [("COMPOSER", 105, 50), ("AUTHOR", 105, 50), ("PUBLISHER", 1050, 1000)]:
            self.assertEqual(membership_fee(cat).amount, Decimal(first), cat)
            self.assertEqual(membership_fee(cat, renewal=True).amount, Decimal(renew), cat)

    def test_catalogue_fee_blocks_of_ten(self):
        cases = {0: 0, 1: 250, 10: 250, 11: 500, 15: 500, 20: 500, 21: 750, 31: 1000, 100: 2500}
        for songs, fee in cases.items():
            self.assertEqual(catalogue_fee(songs), Decimal(fee), f"{songs} songs")

    def test_tariff_is_configurable_without_code(self):
        t = Tariff.objects.get(kind="CATALOGUE_BLOCK")
        t.amount = Decimal("300")
        t.save()
        self.assertEqual(catalogue_fee(15), Decimal("600"))

    def test_iswc_billing_is_off_by_default(self):
        self.assertFalse(billing_enabled())
        with self.settings(ISWC_BILLING_APPROVED=True):  # approved flag alone is not enough: tariff is 0/inactive
            self.assertFalse(billing_enabled())

    def test_missing_tariff_raises_not_zero(self):
        Tariff.objects.filter(kind="MEMBERSHIP_FIRST", category="COMPOSER").delete()
        with self.assertRaises(TariffNotConfigured):
            membership_fee("COMPOSER")
