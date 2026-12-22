from decimal import Decimal

from django.test import TestCase

from apps.memberships.models import Tariff, TariffNotConfigured
from apps.memberships.tariffs import catalogue_fee, catalogue_service_fee, clean_years, membership_fee, membership_price, membership_service_fee
from apps.repertoire.iswc import billing_enabled


class TariffTests(TestCase):
    def test_membership_fees(self):
        for cat, first, renew in [("COMPOSER", 105, 50), ("AUTHOR", 105, 50), ("PUBLISHER", 1050, 1000)]:
            self.assertEqual(membership_fee(cat).amount, Decimal(first), cat)
            self.assertEqual(membership_fee(cat, renewal=True).amount, Decimal(renew), cat)

    def test_catalogue_fee_blocks_of_ten(self):
        cases = {0: "0", 1: "258.75", 10: "258.75", 11: "517.50", 15: "517.50", 20: "517.50", 21: "776.25", 31: "1035", 100: "2587.50"}
        for songs, fee in cases.items():
            self.assertEqual(catalogue_fee(songs), Decimal(fee), f"{songs} songs")

    def test_tariff_is_configurable_without_code(self):
        t = Tariff.objects.get(kind="CATALOGUE_BLOCK")
        t.amount = Decimal("300")
        t.save()
        self.assertEqual(catalogue_fee(15), Decimal("617.50"))

    def test_service_fee_is_k8_75_a_block_even_for_one_song(self):
        for songs, fee in {0: "0", 1: "8.75", 10: "8.75", 11: "17.50", 30: "26.25"}.items():
            self.assertEqual(catalogue_service_fee(songs), Decimal(fee), songs)

    def test_publisher_pays_by_the_year(self):
        for years, first, renew, fee in [(1, 1050, 1050, 50), (3, 3150, 3150, 150)]:
            self.assertEqual(membership_price("PUBLISHER", years=years), Decimal(first))
            self.assertEqual(membership_price("PUBLISHER", renewal=True, years=years), Decimal(renew))
            self.assertEqual(membership_service_fee("PUBLISHER", True, years), Decimal(fee))
        self.assertEqual((membership_service_fee("COMPOSER"), membership_service_fee("AUTHOR", renewal=True)), (Decimal("5"), Decimal("0")))

    def test_years_are_checked(self):
        self.assertEqual((clean_years("PUBLISHER", "3"), clean_years("PUBLISHER", None), clean_years("COMPOSER", 1)), (3, 1, 1))
        for cat, y in [("PUBLISHER", 6), ("PUBLISHER", -1), ("PUBLISHER", "x"), ("COMPOSER", 2)]:
            with self.assertRaises(ValueError):
                clean_years(cat, y)

    def test_iswc_billing_is_off_by_default(self):
        self.assertFalse(billing_enabled())
        with self.settings(ISWC_BILLING_APPROVED=True):  # approved flag alone is not enough: tariff is 0/inactive
            self.assertFalse(billing_enabled())

    def test_missing_tariff_raises_not_zero(self):
        Tariff.objects.filter(kind="MEMBERSHIP_FIRST", category="COMPOSER").delete()
        with self.assertRaises(TariffNotConfigured):
            membership_fee("COMPOSER")
