--- main.py
+++ main.py
@@ -152,36 +152,37 @@
 
 Base.metadata.create_all(bind=engine)
 
-# Actualización automática e independiente de columnas nuevas en PostgreSQL o SQLite
-if DATABASE_URL:
-    pg_migrations = [
-        "ALTER TABLE users ADD COLUMN IF NOT EXISTS active BOOLEAN DEFAULT TRUE",
-        "ALTER TABLE products ALTER COLUMN image_url TYPE TEXT",
-        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS alias VARCHAR DEFAULT ''",
-        "ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS phone VARCHAR DEFAULT ''",
-        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS status VARCHAR DEFAULT 'completada'",
-        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS cancel_reason VARCHAR DEFAULT ''",
-        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS cancelled_by VARCHAR DEFAULT ''",
-        "ALTER TABLE sales ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMP",
-        "ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS sale_folio VARCHAR DEFAULT ''",
-        "ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS transit_at TIMESTAMP",
-        "ALTER TABLE deliveries ADD COLUMN IF NOT EXISTS delivered_at TIMESTAMP",
-    ]
-    for alter_sql in pg_migrations:
-        try:
-            with engine.begin() as conn:
-                conn.execute(text(alter_sql))
-        except Exception:
-            pass
-else:
-    sqlite_migrations = [
-        "ALTER TABLE users ADD COLUMN active BOOLEAN DEFAULT 1",
-        "ALTER TABLE deliveries ADD COLUMN sale_folio VARCHAR DEFAULT ''",
-        "ALTER TABLE deliveries ADD COLUMN transit_at DATETIME",
-        "ALTER TABLE deliveries ADD COLUMN delivered_at DATETIME",
-        "ALTER TABLE suppliers ADD COLUMN phone VARCHAR DEFAULT ''",
-        "ALTER TABLE clients ADD COLUMN alias VARCHAR DEFAULT ''",
-        "ALTER TABLE sales ADD COLUMN status VARCHAR DEFAULT 'completada'",
-        "ALTER TABLE sales ADD COLUMN cancel_reason VARCHAR DEFAULT ''",
-        "ALTER TABLE sales ADD COLUMN cancelled_by VARCHAR DEFAULT ''",
-        "ALTER TABLE sales ADD COLUMN cancelled_at DATETIME",
-    ]
-    for alter_sql in sqlite_migrations:
-        try:
-            with engine.begin() as conn:
-                conn.execute(text(alter_sql))
-        except Exception:
-            pass
+# Migración automática universal: garantiza que TODAS las columnas de TODAS las tablas existan
+def auto_sync_all_columns():
+    for table_name, table in Base.metadata.tables.items():
+        for col in table.columns:
+            if col.primary_key:
+                continue
+            if isinstance(col.type, Boolean):
+                col_ddl = "BOOLEAN DEFAULT TRUE" if DATABASE_URL else "BOOLEAN DEFAULT 1"
+            elif isinstance(col.type, Float):
+                col_ddl = "DOUBLE PRECISION DEFAULT 0" if DATABASE_URL else "FLOAT DEFAULT 0"
+            elif isinstance(col.type, Integer):
+                col_ddl = "INTEGER"
+            elif isinstance(col.type, DateTime):
+                col_ddl = "TIMESTAMP" if DATABASE_URL else "DATETIME"
+            elif isinstance(col.type, Text):
+                col_ddl = "TEXT DEFAULT ''"
+            else:
+                col_ddl = "VARCHAR DEFAULT ''"
+
+            sql = (
+                f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col.name} {col_ddl}"
+                if DATABASE_URL
+                else f"ALTER TABLE {table_name} ADD COLUMN {col.name} {col_ddl}"
+            )
+            try:
+                with engine.begin() as conn:
+                    conn.execute(text(sql))
+            except Exception:
+                pass
+
+    if DATABASE_URL:
+        for extra_sql in [
+            "ALTER TABLE products ALTER COLUMN image_url TYPE TEXT",
+            "UPDATE products SET sku = 'SKU-' || id WHERE sku IS NULL OR sku = ''",
+            "UPDATE products SET active = TRUE WHERE active IS NULL",
+            "UPDATE users SET active = TRUE WHERE active IS NULL",
+            "UPDATE sales SET status = 'completada' WHERE status IS NULL OR status = ''",
+        ]:
+            try:
+                with engine.begin() as conn:
+                    conn.execute(text(extra_sql))
+            except Exception:
+                pass
+
+
+auto_sync_all_columns()
