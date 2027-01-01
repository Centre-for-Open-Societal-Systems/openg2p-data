"""ETH-OAN samples use distinct, synthetic Ethiopian mobile numbers."""
import json
import re
import unittest
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[2] / "packs" / "ETH-OAN" / "samples"
PHONE_RULE = re.compile(r"^(?:\+251|0)[79][0-9]{8}$")


def read(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def canonical(number):
    return "0" + number[4:] if number.startswith("+251") else number


class SamplePhoneNumberTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.individuals = read("individuals.json")
        cls.crop = read("crop_sown.json")
        cls.livestock = read("livestock.json")
        cls.agents = read("development_agents.json")["development_agents"]
        cls.people = {person["individual_id"]: person for person in cls.individuals}

        def person_name(individual_id):
            person = cls.people[individual_id]
            return (person.get("full_name") or " ".join(
                part for part in (person.get("given_name"), person.get("fathers_name")) if part
            )).strip()

        cls.agent_role = {}
        cls.agent_number = {}
        for agent in cls.agents:
            name = person_name(agent["individual_id"]).casefold()
            role = agent["position"]
            individual_number = canonical(cls.people[agent["individual_id"]]["phone"])
            cls.agent_role[name] = role
            cls.agent_number[(name, role)] = individual_number

    def test_series_formats_and_21_unique_people(self):
        phones = [person["phone"] for person in self.individuals]
        self.assertEqual(len(self.individuals), 21)
        self.assertEqual(len({canonical(number) for number in phones}), 21)
        self.assertEqual(
            phones,
            [f"+25191{sequence:07d}" for sequence in range(1, 22)],
        )
        for number in phones:
            self.assertRegex(number, PHONE_RULE)

    def test_staff_numbers_match_the_same_individual_id(self):
        self.assertEqual(len(self.agents), 9)
        for agent in self.agents:
            person = self.people[agent["individual_id"]]
            expected = canonical(person["phone"])
            self.assertRegex(agent["mobile_number"], r"^0[79][0-9]{8}$")
            self.assertTrue(
                agent["mobile_number"] == expected,
                "staff phone must match its individual_id's farmer phone in local form",
            )

    def test_staff_references_match_person_across_files(self):
        def check(name, number):
            role = self.agent_role.get(name.strip().casefold())
            identity = (name.strip().casefold(), role)
            self.assertIn(identity, self.agent_number, "staff name and role must identify a sample DA")
            self.assertTrue(
                number == self.agent_number[identity],
                "staff phone reference must match the same individual's number",
            )

        def scan(value):
            if isinstance(value, dict):
                for name_key, phone_key in (("da_name", "da_mobile_number"),
                                             ("supervisor_name", "supervisor_mobile_number")):
                    if isinstance(value.get(name_key), str) and value.get(phone_key):
                        check(value[name_key], value[phone_key])
                for child in value.values():
                    scan(child)
            elif isinstance(value, list):
                for child in value:
                    scan(child)

        for item in self.crop:
            scan(item)
        for item in self.livestock:
            personnel = item["survey_personnel"]
            check(personnel["surveyor_name"], personnel["surveyor_mobile_number"])
            check(personnel["supervisor_name"], personnel["supervisor_mobile_number"])

    def test_duplicate_pack_copies_match(self):
        base = json.loads((SAMPLES.parents[1] / "ETH" / "samples" / "individuals.json").read_text(encoding="utf-8"))
        self.assertEqual(
            {person["individual_id"]: person["phone"] for person in self.individuals},
            {person["individual_id"]: person["phone"] for person in base},
        )
        additions = json.loads((SAMPLES.parents[2] / "scripts" / "packs" / "eth_oan_additions" / "samples" /
                                "development_agents.json").read_text(encoding="utf-8"))["development_agents"]
        self.assertEqual(
            {agent["individual_id"]: agent["mobile_number"] for agent in self.agents},
            {agent["individual_id"]: agent["mobile_number"] for agent in additions},
        )


if __name__ == "__main__":
    unittest.main()
