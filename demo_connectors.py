"""Create portable receipts using disposable workspaces and real local adapters."""

import json

from connector_gateway import CATALOG
from test_connectors import Connectors


def demo():
    test = Connectors()
    try:
        test.setUp()
        rows = {}
        for name in CATALOG:
            form = test.publish(name)
            job = test.approve(form)
            failed = test.deliver(job, outage=True)
            result = test.deliver(job, 1)
            test.assertEqual(result["state"], "done")
            test.assertEqual(result, test.deliver(job, 1))
            rows[name] = {"job": job, "failed": failed, "done": result}
            if name == "calendar":
                other = test.approve(form)
                rows[name]["conflict"] = {"job": other, **test.deliver(other)}
                test.assertEqual(rows[name]["conflict"]["state"], "blocked")
        return rows
    finally:
        test.doCleanups()


if __name__ == "__main__":
    print(json.dumps(demo(), ensure_ascii=False, indent=2))
