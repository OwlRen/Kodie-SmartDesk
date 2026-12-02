"""Fakes mínimos da interface googleapiclient para testes sem rede."""

import re


class FakeRequest:
    def __init__(self, api, operation, callback):
        self.api = api
        self.operation = operation
        self.callback = callback

    def execute(self):
        failures = self.api.failures.get(self.operation, [])
        if failures:
            raise failures.pop(0)
        self.api.calls.append(self.operation)
        return self.callback()


class FakeSheetsApi:
    def __init__(self, tabs=None, title="SmartDesk AI — Atendimentos"):
        self.title = title
        self.tabs = tabs or {"Tickets": []}
        self.calls = []
        self.failures = {}

    def spreadsheets(self):
        return FakeSpreadsheets(self)


class FakeSpreadsheets:
    def __init__(self, api):
        self.api = api

    def get(self, **kwargs):
        def run():
            return {
                "properties": {"title": self.api.title},
                "sheets": [
                    {"properties": {"sheetId": index + 1, "title": title}}
                    for index, title in enumerate(self.api.tabs)
                ],
            }

        return FakeRequest(self.api, "get", run)

    def batchUpdate(self, **kwargs):
        def run():
            for request in kwargs["body"]["requests"]:
                title = request["addSheet"]["properties"]["title"]
                self.api.tabs.setdefault(title, [])
            return {}

        return FakeRequest(self.api, "batchUpdate", run)

    def values(self):
        return FakeValues(self.api)


class FakeValues:
    def __init__(self, api):
        self.api = api

    @staticmethod
    def _range(range_name):
        match = re.match(r"'((?:[^']|'')+)'!(.*)", range_name)
        if not match:
            raise AssertionError(f"Unexpected range: {range_name}")
        return match.group(1).replace("''", "'"), match.group(2)

    def get(self, **kwargs):
        def run():
            name, cell_range = self._range(kwargs["range"])
            rows = self.api.tabs.get(name, [])
            if cell_range.startswith("A1:"):
                return {"values": rows[:1]} if rows else {}
            if cell_range.startswith("A2:"):
                return {"values": rows[1:]} if len(rows) > 1 else {}
            raise AssertionError(f"Unexpected read range: {cell_range}")

        return FakeRequest(self.api, "read", run)

    def update(self, **kwargs):
        def run():
            name, cell_range = self._range(kwargs["range"])
            rows = self.api.tabs[name]
            values = kwargs["body"]["values"]
            if cell_range.startswith("A1:"):
                if not rows:
                    rows.append(values[0])
                else:
                    rows[0] = values[0]
                return {}
            raise AssertionError(f"Unexpected update range: {cell_range}")

        return FakeRequest(self.api, "write", run)

    def append(self, **kwargs):
        def run():
            name, _ = self._range(kwargs["range"])
            self.api.tabs[name].extend(kwargs["body"]["values"])
            return {}

        return FakeRequest(self.api, "write", run)

    def batchUpdate(self, **kwargs):
        def run():
            for entry in kwargs["body"]["data"]:
                name, cell_range = self._range(entry["range"])
                match = re.match(r"([A-Z]+)(\d+)", cell_range)
                column = self._column_index(match.group(1))
                row_index = int(match.group(2)) - 1
                rows = self.api.tabs[name]
                while len(rows) <= row_index:
                    rows.append([])
                while len(rows[row_index]) <= column:
                    rows[row_index].append("")
                rows[row_index][column] = entry["values"][0][0]
            return {}

        return FakeRequest(self.api, "write", run)

    @staticmethod
    def _column_index(column):
        value = 0
        for char in column:
            value = value * 26 + ord(char) - 64
        return value - 1
