"""ETH-OAN samples use distinct, synthetic Ethiopian mobile numbers."""
import json
import re
import unittest
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[2] / "packs" / "ETH-OAN" / "samples"
PHONE_RULE = re.compile(r"^(?:\+251|0)[79][0-9]{8}$")


def read(name):
    return json.loads((SAMPLES / name).read_text(encoding="utf-8"))


def local_number(sequence):
    return f"091{sequence:07d}"


def international_number(sequence):
    return f"+25191{sequence:07d}"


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

        cls.agent_role = {
            person_name(agent["individual_id"]).casefold(): agent["position"] for agent in cls.agents
        }

    def test_series_formats_and_unique_person_numbers(self):
        farmer_numbers = [person["phone"] for person in self.individuals]
        staff_numbers = [agent["mobile_number"] for agent in self.agents]
        all_references = farmer_numbers + staff_numbers

        def scan(value):
            if isinstance(value, dict):
                for key, number in value.items():
                    if key in {"da_mobile_number", "supervisor_mobile_number"} and number:
                        all_references.append(number)
                for child in value.values():
                    scan(child)
            elif isinstance(value, list):
                for child in value:
                    scan(child)

        for record in self.crop:
            scan(record)
        for record in self.livestock:
            personnel = record["survey_personnel"]
            all_references.extend((personnel["surveyor_mobile_number"], personnel["supervisor_mobile_number"]))

        for number in all_references:
            self.assertRegex(number, PHONE_RULE)
        self.assertEqual(farmer_numbers, [international_number(i) for i in range(1, len(farmer_numbers) + 1)])
        self.assertEqual(
            staff_numbers,
            [local_number(len(farmer_numbers) + i) for i in range(1, len(staff_numbers) + 1)],
        )
        roster = farmer_numbers + staff_numbers
        self.assertEqual(len({canonical(n) for n in roster}), len(roster))
        self.assertTrue({canonical(n) for n in all_references}.issubset({canonical(n) for n in roster}))

    def test_staff_identity_keeps_one_number_across_files(self):
        by_person = {}
        by_phone = {}

        def record(name, number):
            role = self.agent_role[name.strip().casefold()]
            identity = (name.strip().casefold(), role)
            if identity in by_person:
                self.assertEqual(by_person[identity], number)
            by_person[identity] = number
            by_phone.setdefault(canonical(number), set()).add(identity)

        for agent in self.agents:
            person = self.people[agent["individual_id"]]
            name = (person.get("full_name") or " ".join(
                part for part in (person.get("given_name"), person.get("fathers_name")) if part
            )).strip()
            record(name, agent["mobile_number"])

        def scan(value):
            if isinstance(value, dict):
                for name_key, phone_key in (("da_name", "da_mobile_number"),
                                             ("supervisor_name", "supervisor_mobile_number")):
                    if isinstance(value.get(name_key), str) and value.get(phone_key):
                        record(value[name_key], value[phone_key])
                for child in value.values():
                    scan(child)
            elif isinstance(value, list):
                for child in value:
                    scan(child)

        for item in self.crop:
            scan(item)
        for item in self.livestock:
            p = item["survey_personnel"]
            record(p["surveyor_name"], p["surveyor_mobile_number"])
            record(p["supervisor_name"], p["supervisor_mobile_number"])

        self.assertEqual(len(by_person), len(self.agents))
        self.assertTrue(all(len(identities) == 1 for identities in by_phone.values()))

    def test_duplicate_pack_copies_match(self):
        base = json.loads((SAMPLES.parents[1] / "ETH" / "samples" / "individuals.json").read_text(encoding="utf-8"))
        self.assertEqual(
            {p["individual_id"]: p["phone"] for p in self.individuals},
            {p["individual_id"]: p["phone"] for p in base},
        )
        additions = json.loads((SAMPLES.parents[2] / "scripts" / "packs" / "eth_oan_additions" / "samples" /
                                "development_agents.json").read_text(encoding="utf-8"))["development_agents"]
        self.assertEqual(
            {a["individual_id"]: a["mobile_number"] for a in self.agents},
            {a["individual_id"]: a["mobile_number"] for a in additions},
        )


if __name__ == "__main__":
    unittest.main()
