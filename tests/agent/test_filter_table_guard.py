from app.agent.nodes.filter_table import restore_required_filter_tables


def test_restore_required_filter_tables_readds_bound_filter_dimension_table():
    original_table_infos = [
        {
            "name": "fact_order",
            "role": "fact",
            "description": "orders",
            "columns": [
                {
                    "name": "order_amount",
                    "type": "decimal",
                    "role": "metric",
                    "examples": [],
                    "description": "amount",
                    "alias": [],
                },
                {
                    "name": "product_id",
                    "type": "string",
                    "role": "join_key",
                    "examples": [],
                    "description": "product id",
                    "alias": [],
                },
            ],
        },
        {
            "name": "dim_product",
            "role": "dimension",
            "description": "products",
            "columns": [
                {
                    "name": "product_id",
                    "type": "string",
                    "role": "join_key",
                    "examples": [],
                    "description": "product id",
                    "alias": [],
                },
                {
                    "name": "product_name",
                    "type": "string",
                    "role": "dimension",
                    "examples": ["Lays Original Chips 150g"],
                    "description": "product name",
                    "alias": [],
                },
                {
                    "name": "brand",
                    "type": "string",
                    "role": "dimension",
                    "examples": ["Lays"],
                    "description": "brand",
                    "alias": [],
                },
            ],
        },
    ]
    filtered_table_infos = [
        {
            "name": "fact_order",
            "role": "fact",
            "description": "orders",
            "columns": [original_table_infos[0]["columns"][0]],
        }
    ]
    state = {
        "retrieval_selection_result": {
            "selected_filters": [
                {
                    "entity_name": "Lays Original Chips 150g",
                    "bound_column_name": "product_name",
                    "sql_hints": {"table_id": "dim_product"},
                }
            ]
        }
    }

    restored = restore_required_filter_tables(
        filtered_table_infos=filtered_table_infos,
        original_table_infos=original_table_infos,
        state=state,
    )

    dim_product = next(table for table in restored if table["name"] == "dim_product")
    fact_order = next(table for table in restored if table["name"] == "fact_order")
    assert {column["name"] for column in dim_product["columns"]} == {
        "product_id",
        "product_name",
    }
    assert {column["name"] for column in fact_order["columns"]} == {
        "order_amount",
        "product_id",
    }
