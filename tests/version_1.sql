-- An inventory with made-up parts, as version 1.0.0 saved it.
BEGIN TRANSACTION;
CREATE TABLE choices (
            list TEXT NOT NULL,
            value TEXT NOT NULL,
            UNIQUE (list, value)
        );
INSERT INTO "choices" VALUES('led_colors','Red');
INSERT INTO "choices" VALUES('led_colors','Orange');
INSERT INTO "choices" VALUES('led_colors','Amber');
INSERT INTO "choices" VALUES('led_colors','Yellow');
INSERT INTO "choices" VALUES('led_colors','Green');
INSERT INTO "choices" VALUES('led_colors','Blue');
INSERT INTO "choices" VALUES('led_colors','White');
INSERT INTO "choices" VALUES('led_colors','Warm White');
INSERT INTO "choices" VALUES('led_colors','RGB');
INSERT INTO "choices" VALUES('led_colors','Infrared');
CREATE TABLE component_cad (
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('symbol', 'footprint', 'model')),
            filename TEXT NOT NULL,
            content BLOB NOT NULL,
            PRIMARY KEY (component_id, kind)
        );
INSERT INTO "component_cad" VALUES('MCU','footprint','f.kicad_mod',X'28666F6F747072696E742022462220286C617965722022462E4375222929');
CREATE TABLE component_datasheet (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            content BLOB NOT NULL
        , from_link INTEGER NOT NULL DEFAULT 0);
INSERT INTO "component_datasheet" VALUES('MCU',X'255044462D312E37206D616465207570',0);
CREATE TABLE component_fields (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL REFERENCES components(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            value TEXT NOT NULL
        );
INSERT INTO "component_fields" VALUES(1,'R-10K/1%','Manufacturer','Example Inc.');
INSERT INTO "component_fields" VALUES(2,'R-10K/1%','Reel','R-17');
CREATE TABLE "components" (
            id TEXT PRIMARY KEY,
            component_type TEXT NOT NULL,
            category TEXT,
            quantity INTEGER NOT NULL CHECK (quantity >= 0),
            resistance_ohm TEXT,
            tolerance_percent TEXT,
            power_w TEXT,
            capacitance_pf TEXT,
            capacitor_type TEXT,
            voltage_v TEXT,
            size_code TEXT
        , description TEXT NOT NULL DEFAULT '', location TEXT, datasheet_url TEXT, inductance_nh TEXT, current_a TEXT, led_color TEXT, diode_type TEXT);
INSERT INTO "components" VALUES('R-10K/1%','Resistors','Audio - Input',5,'10000','1','0.1',NULL,NULL,NULL,'0603','Made-up part','Drawer A1',NULL,NULL,NULL,NULL,NULL);
INSERT INTO "components" VALUES('D-Z5V1','Diodes',NULL,5,NULL,NULL,NULL,NULL,NULL,'5.1','SOD-123','Made-up part',NULL,NULL,NULL,NULL,NULL,'Zener');
INSERT INTO "components" VALUES('MCU','Others',NULL,5,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'Made-up part',NULL,'https://example.com/mcu.pdf',NULL,NULL,NULL,NULL);
CREATE TABLE deleted_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT NOT NULL,
            description TEXT NOT NULL,
            deleted_at TEXT NOT NULL,
            data TEXT NOT NULL
        );
INSERT INTO "deleted_parts" VALUES(1,'GONE','Made-up part','2026-12-25 11:33:45','{"components": [{"id": "GONE", "component_type": "Others", "category": null, "quantity": 5, "resistance_ohm": null, "tolerance_percent": null, "power_w": null, "capacitance_pf": null, "capacitor_type": null, "voltage_v": null, "size_code": null, "description": "Made-up part", "location": null, "datasheet_url": null, "inductance_nh": null, "current_a": null, "led_color": null, "diode_type": null}], "component_fields": [], "component_cad": [], "component_datasheet": [], "library_items": []}');
CREATE TABLE library_items (
            component_id TEXT PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE
        );
INSERT INTO "library_items" VALUES('MCU');
CREATE TABLE refill_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            component_id TEXT UNIQUE REFERENCES components(id) ON DELETE CASCADE ON UPDATE CASCADE,
            part_number TEXT UNIQUE COLLATE NOCASE,
            digikey_number TEXT,
            description TEXT,
            quantity INTEGER NOT NULL CHECK (quantity > 0)
        );
INSERT INTO "refill_items" VALUES(1,'MCU',NULL,NULL,NULL,10);
INSERT INTO "refill_items" VALUES(2,NULL,'NEW-PART','NEW-ND','x',10);
CREATE TABLE settings (
            name TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
INSERT INTO "settings" VALUES('digikey_client_id','ID');
INSERT INTO "settings" VALUES('digikey_refresh_token','MADE-UP');
CREATE INDEX idx_component_fields_component ON component_fields(component_id);
CREATE INDEX idx_components_type ON components(component_type);
DELETE FROM "sqlite_sequence";
INSERT INTO "sqlite_sequence" VALUES('component_fields',2);
INSERT INTO "sqlite_sequence" VALUES('deleted_parts',1);
INSERT INTO "sqlite_sequence" VALUES('refill_items',2);
COMMIT;
