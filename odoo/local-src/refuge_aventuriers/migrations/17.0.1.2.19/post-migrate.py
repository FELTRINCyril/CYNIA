def migrate(cr, version):
    cr.execute("SELECT to_regclass('public.refuge_service_order')")
    if not cr.fetchone()[0]:
        return

    cr.execute(
        """
        UPDATE pos_order AS po
        SET
            refuge_preparation_state = rso.state,
            refuge_source = COALESCE(rso.source, 'pos'),
            refuge_table_id = rso.table_id,
            refuge_customer_name = rso.customer_name
        FROM refuge_service_order AS rso
        WHERE rso.pos_order_id = po.id
        """
    )

    cr.execute("DROP TABLE IF EXISTS refuge_service_order_line CASCADE")
    cr.execute("DROP TABLE IF EXISTS refuge_service_order CASCADE")

    cr.execute("DELETE FROM ir_model_data WHERE model IN ('refuge.service.order', 'refuge.service.order.line')")
    cr.execute("DELETE FROM ir_model WHERE model IN ('refuge.service.order', 'refuge.service.order.line')")
