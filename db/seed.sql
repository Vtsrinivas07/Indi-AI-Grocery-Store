-- ============================================================================
-- Indi AI Kirana — Demo Seed Data (4 Hyderabad Stores + Full Kirana Catalogue)
-- Center Reference: 17.4485, 78.3915 (Madhapur, Hyderabad)
-- ============================================================================

-- 4 Stores matching Guide Section 9 ("Demo data"):
--   STORE001: ~0.30 km (inside 1 km)
--   STORE003: ~0.42 km (inside 1 km — Full Catalogue Demo Shop: Balaji Kirana)
--   STORE002: ~0.69 km (inside 1 km)
--   STORE004: ~1.85 km (outside 1 km — tests radius filter)
INSERT INTO stores (id, name, owner_phone, address, lat, lng, service_radius_km, min_order_amount, is_active)
VALUES
  ('STORE001', 'Sri Lakshmi Kirana',   '919876543201', 'Kavuri Hills Phase 1, Madhapur, Hyderabad', 17.4512, 78.3915, 1.0, 100.00, true),
  ('STORE002', 'Annapurna Super Mart', '919876543202', 'Image Gardens Road, Madhapur, Hyderabad',   17.4423, 78.3915, 1.0, 100.00, true),
  ('STORE003', 'Balaji Kirana',        '919876543210', 'Ayyappa Society Main Rd, Madhapur, Hyderabad', 17.4523, 78.3915, 1.0, 100.00, true),
  ('STORE004', 'Deccan Mega Needs',    '919876543204', 'Kondapur Main Road, Hyderabad',           17.4651, 78.3915, 1.0, 100.00, true)
ON CONFLICT (id) DO NOTHING;

-- Catalogue Products (English, Hindi, Telugu, Hinglish/Tenglish aliases)
INSERT INTO products (id, name, aliases, category, unit, description)
VALUES
  ('P001', 'Tomatoes (1 kg)',        ARRAY['tomato','tomatoes','tamatar','టమాట','1kg tomato'],           'vegetables', 'kg',    'Fresh farm tomatoes 1 kg'),
  ('P002', 'Onions (1 kg)',          ARRAY['onion','onions','pyaz','ullipayalu','ఉల్లిపాయలు'],          'vegetables', 'kg',    'Red cooking onions 1 kg'),
  ('P003', 'Potatoes (1 kg)',        ARRAY['potato','potatoes','aloo','bangaladumpa','బంగాళాదుంప'],      'vegetables', 'kg',    'Fresh potatoes 1 kg'),
  ('P004', 'Basmati Rice (1 kg)',    ARRAY['rice','basmati','chawal','biyyam','బియ్యం'],                 'grains',     'kg',    'Long-grain basmati rice 1 kg'),
  ('P005', 'Toor Dal (1 kg)',        ARRAY['dal','toor dal','lentils','pappu','పప్పు','arhar dal'],      'pulses',     'kg',    'Unpolished toor dal 1 kg'),
  ('P006', 'Aashirvaad Atta (5 kg)', ARRAY['atta','wheat flour','gehun','godhuma pindi','గోధుమ పిండి'],  'grains',     '5kg',   'Whole wheat chakki atta 5 kg pack'),
  ('P007', 'Farm Eggs (1 dozen)',    ARRAY['eggs','egg','anda','gudlu','గుడ్లు','12 eggs'],              'dairy',      'dozen', 'Fresh farm eggs pack of 12'),
  ('P008', 'Sunflower Oil (1 L)',    ARRAY['oil','cooking oil','sunflower oil','tel','నూనె','nune'],      'oils',       'litre', 'Refined sunflower cooking oil 1 litre'),
  ('P009', 'Refined Sugar (1 kg)',   ARRAY['sugar','cheeni','shakkar','panchadara','పంచదార'],           'staples',    'kg',    'Fine crystal white sugar 1 kg'),
  ('P010', 'Amul Butter (100 g)',    ARRAY['butter','makhan','venna','amul butter'],                      'dairy',      '100g',  'Pasteurised salted butter 100 g'),
  ('P011', 'Heritage Curd (500 g)',  ARRAY['curd','dahi','perugu','పెరుగు','yogurt'],                   'dairy',      '500g',  'Fresh thick curd pouch 500 g'),
  ('P012', 'Malai Paneer (200 g)',   ARRAY['paneer','cottage cheese','పనీర్'],                            'dairy',      '200g',  'Fresh soft paneer 200 g'),
  ('P013', 'Red Label Tea (250 g)',  ARRAY['tea','chai','chai patti','teapowder','టీ పొడి'],              'beverages',  '250g',  'Assam leaf tea 250 g pack'),
  ('P014', 'Instant Noodles (Pack)', ARRAY['noodles','maggi','maggie'],                                   'snacks',     'pack',  'Masala instant noodles 4-pack'),
  ('P015', 'Fresh Coriander',        ARRAY['coriander','dhaniya','kothimeera','కొత్తిమీర','cilantro'],    'vegetables', 'bunch', 'Fresh green coriander bunch'),
  ('P016', 'Green Chillies (250 g)', ARRAY['chilli','chillies','mirchi','hari mirch','pachimirchi'],      'vegetables', '250g',  'Fresh spicy green chillies 250 g'),
  ('P017', 'Toor Dal (500 g)',       ARRAY['half kg dal','500g dal','aadha kilo dal','ara kg pappu'],     'pulses',     '500g',  'Toor dal half kg pack'),
  ('P018', 'Parle-G Biscuits',       ARRAY['biscuit','biscuits','parle g','chai biscuit'],                'snacks',     'pack',  'Glucose biscuits family pack'),
  ('P019', 'Tata Sampann Poha',      ARRAY['poha','atukulu','flattened rice','aval'],                     'breakfast',  '500g',  'Thick white poha 500 g'),
  ('P020', 'Vim Dishwash Gel',       ARRAY['vim','dishwash','bartan liquid','soap'],                      'household',  '500ml', 'Lemon dishwash liquid 500 ml'),
  ('P022', 'Heritage Milk',          ARRAY['milk','doodh','palu','పాలు','heritage milk','1l milk'],       'dairy',      'litre', 'Heritage toned fresh milk 1 litre'),
  ('P023', 'White Bread',            ARRAY['bread','white bread','pav','double roti','బ్రెడ్'],            'bakery',     'loaf',  'Fresh sliced white bread loaf'),
  ('P024', 'Tata Salt',              ARRAY['salt','namak','uppu','ఉప్పు','tata salt'],                   'staples',    'kg',    'Tata iodised crystal salt 1 kg')
ON CONFLICT (id) DO NOTHING;

-- STORE003 (Balaji Kirana): Full Catalogue (matches Guide exact prices: Salt 32, Milk 60, Bread 45)
INSERT INTO store_products (store_id, product_id, price, stock_qty, is_available)
VALUES
  ('STORE003', 'P024', 32.00,  50, true),
  ('STORE003', 'P022', 60.00,  40, true),
  ('STORE003', 'P023', 45.00,  30, true),
  ('STORE003', 'P001', 34.00,  60, true),
  ('STORE003', 'P002', 28.00,  80, true),
  ('STORE003', 'P003', 24.00,  70, true),
  ('STORE003', 'P004', 90.00,  45, true),
  ('STORE003', 'P005', 135.00, 35, true),
  ('STORE003', 'P006', 265.00, 20, true),
  ('STORE003', 'P007', 90.00,  25, true),
  ('STORE003', 'P008', 145.00, 30, true),
  ('STORE003', 'P009', 48.00,  50, true),
  ('STORE003', 'P010', 58.00,  25, true),
  ('STORE003', 'P011', 42.00,  30, true),
  ('STORE003', 'P012', 95.00,  18, true),
  ('STORE003', 'P013', 140.00, 22, true),
  ('STORE003', 'P014', 56.00,  40, true),
  ('STORE003', 'P015', 15.00,  40, true),
  ('STORE003', 'P016', 22.00,  35, true),
  ('STORE003', 'P017', 72.00,  30, true),
  ('STORE003', 'P018', 25.00,  60, true),
  ('STORE003', 'P019', 48.00,  25, true),
  ('STORE003', 'P020', 110.00, 20, true)
ON CONFLICT (store_id, product_id) DO NOTHING;

-- STORE001 (Sri Lakshmi Kirana): Produce, Staples & Dairy subset (also exercises split-order when combined with STORE002)
INSERT INTO store_products (store_id, product_id, price, stock_qty, is_available)
VALUES
  ('STORE001', 'P001', 30.00,  40, true),
  ('STORE001', 'P002', 25.00,  50, true),
  ('STORE001', 'P003', 22.00,  45, true),
  ('STORE001', 'P004', 85.00,  30, true),
  ('STORE001', 'P005', 130.00, 25, true),
  ('STORE001', 'P008', 140.00, 20, true),
  ('STORE001', 'P009', 46.00,  35, true),
  ('STORE001', 'P015', 12.00,  30, true),
  ('STORE001', 'P024', 30.00,  40, true)
ON CONFLICT (store_id, product_id) DO NOTHING;

-- STORE002 (Annapurna Super Mart): Bakery, Dairy & Household subset
INSERT INTO store_products (store_id, product_id, price, stock_qty, is_available)
VALUES
  ('STORE002', 'P022', 62.00,  30, true),
  ('STORE002', 'P023', 46.00,  25, true),
  ('STORE002', 'P010', 56.00,  20, true),
  ('STORE002', 'P011', 40.00,  25, true),
  ('STORE002', 'P012', 92.00,  15, true),
  ('STORE002', 'P013', 138.00, 20, true),
  ('STORE002', 'P014', 54.00,  35, true),
  ('STORE002', 'P018', 25.00,  50, true),
  ('STORE002', 'P020', 105.00, 18, true)
ON CONFLICT (store_id, product_id) DO NOTHING;

-- STORE004 (Deccan Mega Needs — 1.85 km away, intentionally outside 1 km radius)
INSERT INTO store_products (store_id, product_id, price, stock_qty, is_available)
VALUES
  ('STORE004', 'P024', 29.00, 100, true),
  ('STORE004', 'P022', 58.00, 100, true),
  ('STORE004', 'P023', 42.00, 100, true),
  ('STORE004', 'P004', 82.00, 100, true),
  ('STORE004', 'P005', 125.00, 100, true)
ON CONFLICT (store_id, product_id) DO NOTHING;
