SELECT COUNT(*) AS orders,
       SUM(is_on_time) AS on_time_orders,
       SUM(is_on_time) / COUNT(*) AS on_time_rate
FROM demo.delivery_orders
WHERE dt = '20260312'
