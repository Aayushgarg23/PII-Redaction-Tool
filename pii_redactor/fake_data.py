"""
fake_data.py

Turns a real PII value into a fake-but-realistic looking replacement,
using Faker. Values are cached so the same original always maps to the
same fake value everywhere it appears in the document (e.g. every
occurrence of one person's email becomes the same fake email).
"""

import re
from faker import Faker

fake = Faker()
Faker.seed(42)  # keep output reproducible between runs


class FakeMapper:
    def __init__(self):
        self.cache = {}          # (type, original) -> fake value
        self.name_tokens = {}    # individual name word -> fake word
        self.name_token_count = 0

    def _cached(self, cache_key, make_value):
        key = cache_key[0], cache_key[1].strip().lower()
        if key not in self.cache:
            self.cache[key] = make_value()
        return self.cache[key]

    def email(self, original):
        return self._cached(("EMAIL", original), fake.unique.email)

    def phone(self, original):
        return self._cached(("PHONE", original), lambda: fake.numerify("+91 ##########"))

    def ip(self, original):
        return self._cached(("IP", original), fake.ipv4)

    def ssn(self, original):
        return self._cached(("SSN", original), fake.ssn)

    def pan(self, original):
        return self._cached(("PAN", original), lambda: fake.bothify("?????####?").upper())

    def din(self, original):
        return self._cached(("DIN", original), lambda: fake.numerify("########"))

    def credit_card(self, original):
        return self._cached(("CC", original), fake.credit_card_number)

    def dob(self, original):
        return self._cached(
            ("DOB", original),
            lambda: fake.date_of_birth(minimum_age=25, maximum_age=70).strftime("%d %B %Y"),
        )

    def address(self, original):
        return self._cached(("ADDR", original), lambda: fake.address().replace("\n", ", "))

    def company(self, original):
        return self._cached(("ORG", original), fake.company)

    def name(self, original):
        # Split into words but keep the spaces/commas so the shape of the
        # name is preserved ("Kushal Hegde," -> "James Miller,").
        parts = re.split(r"(\s+)", original)
        result = []
        for part in parts:
            word = part.strip(",")
            if not word or word.isspace():
                result.append(part)
                continue
            key = word.lower()
            if key not in self.name_tokens:
                # Simple rule: first word of a name -> fake first name,
                # every word after that -> fake last name. Not perfect
                # coreference resolution, but keeps the same person's
                # name consistent throughout the document.
                if self.name_token_count % 2 == 0:
                    self.name_tokens[key] = fake.first_name()
                else:
                    self.name_tokens[key] = fake.last_name()
                self.name_token_count += 1
            fake_word = self.name_tokens[key]
            if word.endswith(","):
                fake_word += ","
            result.append(fake_word)
        return "".join(result)
