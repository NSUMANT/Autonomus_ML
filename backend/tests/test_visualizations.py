from __future__ import annotations

import io
import uuid

import pandas as pd
from fastapi.testclient import TestClient


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def upload_csv(client: TestClient, token: str, filename: str, content: str) -> dict:
    response = client.post(
        "/datasets/upload",
        headers=headers(token),
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()


SAMPLE_CSV = """region,revenue,units,active,ordered_on,rating
North,100,3,true,2024-01-01,4.5
South,250,5,false,2024-01-02,3.0
North,150,2,true,2024-01-03,5.0
East,300,7,true,2024-01-04,
West,50,1,false,2024-01-05,2.5
South,200,4,true,2024-01-06,4.0
"""


def test_columns_endpoint_profiles_owned_dataset(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)

    response = client.get(f"/visualizations/columns/{dataset['id']}", headers=headers(token))
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["dataset_id"] == dataset["id"]
    assert payload["row_count"] == 6
    assert payload["column_count"] == 6
    profiles = {column["name"]: column for column in payload["columns"]}
    assert profiles["revenue"]["semantic_type"] == "numerical"
    assert profiles["region"]["semantic_type"] == "categorical"
    assert profiles["active"]["semantic_type"] == "boolean"
    assert profiles["ordered_on"]["semantic_type"] == "datetime"
    assert profiles["rating"]["missing_count"] == 1
    assert "storage_key" not in response.text
    assert str(dataset["id"]) not in payload["dataset_name"]


def test_columns_endpoint_requires_auth_and_rejects_other_owner(client: TestClient, register_and_login):
    alice_token, _ = register_and_login("Alice", "alice@example.com")
    bob_token, _ = register_and_login("Bob", "bob@example.com")
    dataset = upload_csv(client, alice_token, "private.csv", "value\n1\n")

    assert client.get(f"/visualizations/columns/{dataset['id']}").status_code == 401
    assert client.get(f"/visualizations/columns/{dataset['id']}", headers=headers(bob_token)).status_code == 404
    assert client.get(f"/visualizations/columns/{uuid.uuid4()}", headers=headers(alice_token)).status_code == 404


def test_bar_chart_counts_sums_and_sorts(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)
    base = {"dataset_id": dataset["id"], "chart_type": "bar", "x_column": "region"}

    counted = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={**base, "aggregation": "count", "sort": "category_asc"},
    )
    assert counted.status_code == 200, counted.text
    counted_data = counted.json()["data"]
    assert counted_data["labels"] == ["East", "North", "South", "West"]
    assert counted_data["values"] == [1, 2, 2, 1]

    summed = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={**base, "y_column": "revenue", "aggregation": "sum", "sort": "value_desc"},
    )
    assert summed.status_code == 200, summed.text
    summed_data = summed.json()["data"]
    assert summed_data["labels"][0] == "South"
    assert summed_data["values"][0] == 450
    assert summed.json()["title"] == "Sum of revenue by region"


def test_pie_chart_counts_values_and_percentages(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)
    response = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "pie",
            "x_column": "region",
            "y_column": "units",
            "aggregation": "sum",
            "sort": "value_desc",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["labels"][0] == "South"
    assert data["values"][0] == 9
    assert abs(sum(data["percentages"]) - 100) < 0.1


def test_scatter_numerical_colour_and_grouped_line_series(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)

    grouped_bar = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "bar",
            "x_column": "region",
            "y_column": "revenue",
            "group_column": "active",
            "aggregation": "sum",
        },
    )
    assert grouped_bar.status_code == 200, grouped_bar.text
    grouped_data = grouped_bar.json()["data"]
    assert len(grouped_data["series"]) == 2
    assert len(grouped_data["labels"]) == len(grouped_data["values"])
    assert grouped_data["group_label"] == "active"

    scatter = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "scatter",
            "x_column": "revenue",
            "y_column": "units",
            "color_column": "rating",
        },
    )
    assert scatter.status_code == 200, scatter.text
    scatter_data = scatter.json()["data"]
    assert scatter_data["color_label"] == "rating"
    assert len(scatter_data["points"]) == 6
    assert sum("color_value" in point for point in scatter_data["points"]) == 5

    line = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "line",
            "x_column": "ordered_on",
            "y_column": "revenue",
            "group_column": "region",
            "aggregation": "mean",
            "sort": "x_asc",
        },
    )
    assert line.status_code == 200, line.text
    line_data = line.json()["data"]
    assert line_data["groups"] == ["East", "North", "South", "West"]
    assert all("group" in point for point in line_data["points"])


def test_histogram_bins_and_box_plot_groups(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)

    histogram = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": dataset["id"], "chart_type": "histogram", "x_column": "revenue", "bins": 4},
    )
    assert histogram.status_code == 200, histogram.text
    bins = histogram.json()["data"]["bins"]
    assert len(bins) == 4
    assert sum(item["count"] for item in bins) == 6

    box = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "box",
            "x_column": "revenue",
            "group_column": "region",
        },
    )
    assert box.status_code == 200, box.text
    groups = {group["label"]: group for group in box.json()["data"]["groups"]}
    assert set(groups) == {"North", "South", "East", "West"}
    assert groups["North"]["median"] == 125
    assert groups["North"]["q1"] == 112.5
    assert groups["North"]["q3"] == 137.5
    assert groups["North"]["lower_whisker"] == 100
    assert groups["North"]["upper_whisker"] == 150


def test_scatter_and_line_charts(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)

    scatter = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "scatter",
            "x_column": "revenue",
            "y_column": "rating",
            "group_column": "region",
            "opacity": 0.6,
            "point_size": 7,
        },
    )
    assert scatter.status_code == 200, scatter.text
    scatter_payload = scatter.json()
    assert len(scatter_payload["data"]["points"]) == 5
    assert scatter_payload["data"]["opacity"] == 0.6
    assert scatter_payload["data"]["point_size"] == 7
    assert scatter_payload["summary"]["missing_values_skipped"] == 1

    line = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "line",
            "x_column": "ordered_on",
            "y_column": "revenue",
            "aggregation": "mean",
            "sort": "x_asc",
        },
    )
    assert line.status_code == 200, line.text
    points = line.json()["data"]["points"]
    assert len(points) == 6
    assert points[0]["x"].startswith("2024-01-01")
    assert points[-1]["x"].startswith("2024-01-06")


def test_line_aggregation_does_not_report_missing_rows(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "repeated-x.csv", "x,y\n1,10\n1,20\n2,30\n2,40\n")

    response = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "line",
            "x_column": "x",
            "y_column": "y",
            "aggregation": "mean",
            "sort": "x_asc",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert len(payload["data"]["points"]) == 2
    assert payload["summary"]["rows_used"] == 4
    assert payload["summary"]["missing_values_skipped"] == 0
    assert payload["summary"]["truncated"] is False


def test_heatmap_pearson_correlation_and_constant_columns(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(
        client,
        token,
        "correlation.csv",
        "x,y,z,constant\n1,2,5,7\n2,4,4,7\n3,6,3,7\n4,8,2,7\n",
    )
    response = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "heatmap",
            "columns": ["x", "y", "z", "constant"],
            "correlation": "pearson",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    data = payload["data"]
    assert data["columns"] == ["x", "y", "z", "constant"]
    assert data["matrix"][0][1] == 1.0
    assert data["matrix"][0][2] == -1.0
    assert data["matrix"][0][3] is None
    assert data["counts"][0][1] == 4
    assert any("constant" in warning.lower() for warning in payload["summary"]["warnings"])


def test_generate_rejects_other_owner_and_supports_spearman(client: TestClient, register_and_login):
    alice_token, _ = register_and_login("Alice", "alice@example.com")
    bob_token, _ = register_and_login("Bob", "bob@example.com")
    dataset = upload_csv(client, alice_token, "monotonic.csv", "x,y\n1,10\n2,20\n3,30\n4,40\n")

    denied = client.post(
        "/visualizations/generate",
        headers=headers(bob_token),
        json={"dataset_id": dataset["id"], "chart_type": "histogram", "x_column": "x"},
    )
    assert denied.status_code == 404

    response = client.post(
        "/visualizations/generate",
        headers=headers(alice_token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "heatmap",
            "columns": ["x", "y"],
            "correlation": "spearman",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["method"] == "spearman"
    assert data["matrix"][0][1] == 1.0
    assert data["matrix"][1][0] == 1.0


def test_invalid_chart_configurations_return_clear_400(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)
    high_cardinality = upload_csv(
        client,
        token,
        "identifiers.csv",
        "identifier,value\n" + "\n".join(f"{index},{index}" for index in range(25)) + "\n",
    )
    negative_values = upload_csv(client, token, "negative.csv", "category,value\nA,5\nB,-2\n")
    base = {"dataset_id": dataset["id"]}

    cases = [
        ({**base, "chart_type": "bar", "x_column": "missing"}, "does not exist"),
        ({**base, "dataset_id": high_cardinality["id"], "chart_type": "bar", "x_column": "identifier"}, "category"),
        ({**base, "chart_type": "histogram", "x_column": "region"}, "numerical"),
        ({**base, "chart_type": "bar", "x_column": "region", "aggregation": "sum"}, "value column"),
        ({**base, "chart_type": "scatter", "x_column": "revenue", "y_column": "revenue"}, "different columns"),
        ({**base, "chart_type": "line", "x_column": "region", "y_column": "revenue"}, "numerical or date/time"),
        ({**base, "chart_type": "heatmap", "columns": ["revenue"]}, "at least two"),
        ({**base, "dataset_id": negative_values["id"], "chart_type": "pie", "x_column": "category",
          "y_column": "value", "aggregation": "sum"}, "non-negative"),
    ]
    for payload, expected in cases:
        response = client.post("/visualizations/generate", headers=headers(token), json=payload)
        assert response.status_code == 400, (payload, response.status_code, response.text)
        assert expected in response.json()["detail"].lower(), response.text


def test_invalid_request_schema_returns_422(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)
    base = {"dataset_id": dataset["id"], "chart_type": "histogram", "x_column": "revenue"}

    assert client.post("/visualizations/generate", headers=headers(token), json={**base, "bins": 1}).status_code == 422
    assert client.post("/visualizations/generate", headers=headers(token), json={**base, "bins": 101}).status_code == 422
    assert client.post("/visualizations/generate", headers=headers(token), json={**base, "bogus": True}).status_code == 422
    assert client.post("/visualizations/generate", headers=headers(token), json={**base, "chart_type": "violin"}).status_code == 422


def test_empty_and_missing_value_datasets(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    empty = upload_csv(client, token, "empty.csv", "amount,category\n")
    columns = client.get(f"/visualizations/columns/{empty['id']}", headers=headers(token))
    assert columns.status_code == 200
    assert columns.json()["row_count"] == 0
    assert len(columns.json()["columns"]) == 2

    bar = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": empty["id"], "chart_type": "bar", "x_column": "category"},
    )
    assert bar.status_code == 200, bar.text
    assert bar.json()["data"]["labels"] == []

    histogram = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": empty["id"], "chart_type": "histogram", "x_column": "amount"},
    )
    assert histogram.status_code == 200
    assert histogram.json()["data"]["bins"] == []
    assert any("no numerical values" in warning.lower() for warning in histogram.json()["summary"]["warnings"])

    missing = upload_csv(client, token, "missing.csv", "amount,category\n1,A\n,B\n3,\n")
    missing_bar = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": missing["id"], "chart_type": "bar", "x_column": "category"},
    )
    assert missing_bar.status_code == 200
    assert missing_bar.json()["data"]["labels"] == ["A", "B", "(missing)"]
    assert missing_bar.json()["data"]["values"] == [1, 1, 1]
    assert any("no category value" in warning.lower() for warning in missing_bar.json()["summary"]["warnings"])


def test_scatter_limits_group_series(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    rows = "\n".join(f"g{index},{index},{index * 2}" for index in range(1, 16))
    dataset = upload_csv(client, token, "groups.csv", f"group,x,y\n{rows}\n")

    response = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "scatter",
            "x_column": "x",
            "y_column": "y",
            "group_column": "group",
        },
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    groups = payload["data"]["groups"]
    assert len(groups) <= 12
    assert "Other" in groups
    assert len(payload["data"]["points"]) == 15
    assert any("combined" in warning.lower() for warning in payload["summary"]["warnings"])


def test_non_finite_values_are_reported_consistently(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "nonfinite.csv", "value\n1\n2\ninf\nnan\n")

    histogram = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": dataset["id"], "chart_type": "histogram", "x_column": "value", "bins": 2},
    )
    assert histogram.status_code == 200, histogram.text
    assert histogram.json()["summary"]["missing_values_skipped"] == 2
    assert histogram.json()["summary"]["rows_used"] == 2

    box = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": dataset["id"], "chart_type": "box", "x_column": "value"},
    )
    assert box.status_code == 200, box.text
    assert box.json()["summary"]["missing_values_skipped"] == 2
    assert box.json()["summary"]["rows_used"] == 2


def test_heatmap_reports_all_missing_columns_separately(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "missing-column.csv", "x,y,empty\n1,2,\n2,4,\n3,6,\n")

    response = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "heatmap",
            "columns": ["x", "y", "empty"],
            "correlation": "pearson",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["matrix"][0][2] is None
    warnings = " ".join(response.json()["summary"]["warnings"]).lower()
    assert "no valid numerical values" in warnings
    assert "constant column" not in warnings


def test_invalid_dataset_ids_and_unauthorized_generate(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)

    assert client.post("/visualizations/generate", json={
        "dataset_id": dataset["id"], "chart_type": "histogram", "x_column": "revenue"
    }).status_code == 401
    assert client.get("/visualizations/columns/not-a-uuid", headers=headers(token)).status_code == 422
    assert client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": str(uuid.uuid4()), "chart_type": "histogram", "x_column": "revenue"},
    ).status_code == 404


def test_generation_never_modifies_original_file(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    dataset = upload_csv(client, token, "sales.csv", SAMPLE_CSV)
    before = client.get(f"/datasets/{dataset['id']}/file", headers=headers(token)).content

    response = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": dataset["id"], "chart_type": "bar", "x_column": "region", "y_column": "revenue",
              "aggregation": "sum", "sort": "value_desc"},
    )
    assert response.status_code == 200
    after = client.get(f"/datasets/{dataset['id']}/file", headers=headers(token)).content
    assert before == after


def test_category_limit_combines_or_omits_categories_explicitly(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    rows = "\n".join(f"cat{i},{i}" for i in range(1, 16))
    dataset = upload_csv(client, token, "many.csv", f"category,value\n{rows}\n")

    count = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={"dataset_id": dataset["id"], "chart_type": "bar", "x_column": "category"},
    )
    assert count.status_code == 200
    assert len(count.json()["data"]["labels"]) == 13
    assert count.json()["data"]["labels"][-1] == "Other"
    warnings = " ".join(count.json()["summary"]["warnings"]).lower()
    assert "combined into" in warnings

    average = client.post(
        "/visualizations/generate",
        headers=headers(token),
        json={
            "dataset_id": dataset["id"],
            "chart_type": "bar",
            "x_column": "category",
            "y_column": "value",
            "aggregation": "mean",
        },
    )
    assert average.status_code == 200
    assert len(average.json()["data"]["labels"]) == 12
    assert "omitted" in " ".join(average.json()["summary"]["warnings"]).lower()
