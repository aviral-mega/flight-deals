"""Airports for the airport picker ("+ Add route" and the search bar): country -> "CODE City" list.
Only names for picking: any of them can be searched; the daily scans use the lists in flight_tracker.py."""

UAE = {"UAE": "DXB Dubai|AUH Abu Dhabi|SHJ Sharjah|RKT Ras Al Khaimah|DWC Dubai World Central|FJR Fujairah"}

WORLD = {
    "India": "DEL Delhi|IXC Chandigarh|ATQ Amritsar|BOM Mumbai|COK Kochi|TRV Thiruvananthapuram|CCJ Kozhikode|CNN Kannur|"
             "BLR Bengaluru|HYD Hyderabad|MAA Chennai|GOI Goa (Dabolim)|GOX Goa (Mopa)|AMD Ahmedabad|JAI Jaipur|LKO Lucknow|"
             "PNQ Pune|VNS Varanasi|CCU Kolkata|NMI Navi Mumbai|DXN Noida|SXR Srinagar|IXJ Jammu|DED Dehradun|IXE Mangaluru|"
             "TRZ Tiruchirappalli|CJB Coimbatore|IXM Madurai|VTZ Visakhapatnam|VGA Vijayawada|NAG Nagpur|IDR Indore|BHO Bhopal|"
             "STV Surat|BDQ Vadodara|UDR Udaipur|JDH Jodhpur|PAT Patna|GAY Gaya|IXR Ranchi|BBI Bhubaneswar|RPR Raipur|"
             "GAU Guwahati|IXB Bagdogra|IMF Imphal|AYJ Ayodhya",
    "Nepal": "KTM Kathmandu|PKR Pokhara", "Sri Lanka": "CMB Colombo", "Maldives": "MLE Male|GAN Gan",
    "Bangladesh": "DAC Dhaka|CGP Chittagong", "Bhutan": "PBH Paro",
    "Thailand": "BKK Bangkok|DMK Bangkok Don Mueang|HKT Phuket|KBV Krabi|CNX Chiang Mai|USM Koh Samui|HDY Hat Yai",
    "Malaysia": "KUL Kuala Lumpur|LGK Langkawi|PEN Penang|BKI Kota Kinabalu|KCH Kuching|JHB Johor Bahru",
    "Singapore": "SIN Singapore", "Indonesia": "DPS Bali|CGK Jakarta|SUB Surabaya|LOP Lombok|YIA Yogyakarta",
    "Vietnam": "SGN Ho Chi Minh City|HAN Hanoi|DAD Da Nang|PQC Phu Quoc|CXR Nha Trang", "Cambodia": "KTI Phnom Penh|SAI Siem Reap",
    "Laos": "VTE Vientiane|LPQ Luang Prabang", "Philippines": "MNL Manila|CEB Cebu|MPH Boracay (Caticlan)|KLO Kalibo",
    "Hong Kong": "HKG Hong Kong", "Macau": "MFM Macau", "Taiwan": "TPE Taipei",
    "China": "CAN Guangzhou|PVG Shanghai|PEK Beijing|SZX Shenzhen|CTU Chengdu|KMG Kunming|SYX Sanya",
    "Japan": "TYO Tokyo|OSA Osaka|FUK Fukuoka|CTS Sapporo", "South Korea": "ICN Seoul|PUS Busan|CJU Jeju",
    "Bahrain": "BAH Bahrain", "Qatar": "DOH Doha", "Kuwait": "KWI Kuwait City", "Oman": "MCT Muscat|SLL Salalah|KHS Khasab",
    "Saudi Arabia": "RUH Riyadh|JED Jeddah|DMM Dammam|MED Medina|AHB Abha|ULH AlUla|TIF Taif|TUU Tabuk|RSI Red Sea",
    "Jordan": "AMM Amman|AQJ Aqaba", "Lebanon": "BEY Beirut", "Iraq": "EBL Erbil|BGW Baghdad|NJF Najaf",
    "Egypt": "CAI Cairo|SPX Giza (Sphinx)|HRG Hurghada|SSH Sharm El Sheikh|HBE Alexandria|LXR Luxor",
    "Turkey": "IST Istanbul|SAW Istanbul Sabiha|AYT Antalya|TZX Trabzon|ESB Ankara|ADB Izmir|DLM Dalaman|BJV Bodrum",
    "Georgia": "TBS Tbilisi|BUS Batumi|KUT Kutaisi", "Armenia": "EVN Yerevan", "Azerbaijan": "GYD Baku|GBB Gabala",
    "Kazakhstan": "ALA Almaty|NQZ Astana|CIT Shymkent", "Uzbekistan": "TAS Tashkent|SKD Samarkand", "Kyrgyzstan": "BSZ Bishkek|OSS Osh",
    "Tajikistan": "DYU Dushanbe", "Turkmenistan": "ASB Ashgabat", "Mongolia": "UBN Ulaanbaatar",
    "Russia": "MOW Moscow|LED St Petersburg|KZN Kazan|AER Sochi|SVX Ekaterinburg|MCX Makhachkala|MRV Mineralnye Vody|GRV Grozny",
    "Belarus": "MSQ Minsk", "Mauritius": "MRU Mauritius", "Seychelles": "SEZ Mahe", "Kenya": "NBO Nairobi|MBA Mombasa",
    "Tanzania": "ZNZ Zanzibar|DAR Dar es Salaam|JRO Kilimanjaro", "Ethiopia": "ADD Addis Ababa", "Uganda": "EBB Entebbe",
    "Rwanda": "KGL Kigali", "South Africa": "JNB Johannesburg|CPT Cape Town|DUR Durban", "Morocco": "CMN Casablanca|RAK Marrakech|AGA Agadir",
    "Tunisia": "TUN Tunis", "Madagascar": "TNR Antananarivo",
    "United Kingdom": "LON London|LGW London Gatwick|MAN Manchester|BHX Birmingham|EDI Edinburgh|GLA Glasgow", "Ireland": "DUB Dublin",
    "France": "PAR Paris|NCE Nice|LYS Lyon", "Germany": "FRA Frankfurt|MUC Munich|BER Berlin|DUS Dusseldorf|HAM Hamburg",
    "Italy": "ROM Rome|MIL Milan|VCE Venice|NAP Naples|BLQ Bologna|CTA Catania", "Spain": "MAD Madrid|BCN Barcelona|AGP Malaga",
    "Portugal": "LIS Lisbon|OPO Porto", "Switzerland": "ZRH Zurich|GVA Geneva", "Austria": "VIE Vienna|SZG Salzburg",
    "Netherlands": "AMS Amsterdam", "Belgium": "BRU Brussels", "Greece": "ATH Athens|JTR Santorini|HER Crete|SKG Thessaloniki",
    "Cyprus": "LCA Larnaca|PFO Paphos", "Malta": "MLA Malta", "Hungary": "BUD Budapest", "Czechia": "PRG Prague",
    "Poland": "WAW Warsaw|KRK Krakow", "Romania": "BUH Bucharest", "Bulgaria": "SOF Sofia", "Serbia": "BEG Belgrade",
    "Bosnia": "SJJ Sarajevo", "Croatia": "ZAG Zagreb|DBV Dubrovnik", "Montenegro": "TIV Tivat|TGD Podgorica", "Albania": "TIA Tirana",
    "Denmark": "CPH Copenhagen", "Sweden": "ARN Stockholm", "Norway": "OSL Oslo|TOS Tromso", "Finland": "HEL Helsinki", "Iceland": "KEF Reykjavik",
    "United States": "NYC New York|WAS Washington|CHI Chicago|LAX Los Angeles|SFO San Francisco|MIA Miami|ORL Orlando|DFW Dallas",
    "Canada": "YTO Toronto|YVR Vancouver|YMQ Montreal", "Australia": "SYD Sydney|MEL Melbourne|PER Perth|BNE Brisbane",
    "New Zealand": "AKL Auckland", "Colombia": "BOG Bogota|MDE Medellin|CTG Cartagena", "Brazil": "SAO Sao Paulo|RIO Rio de Janeiro",
}

# How people type them -> the name used above
ALIASES = {"emirates": "UAE", "united arab emirates": "UAE", "u.a.e": "UAE", "ksa": "Saudi Arabia", "saudi": "Saudi Arabia", "uk": "United Kingdom",
           "england": "United Kingdom", "usa": "United States", "america": "United States", "korea": "South Korea",
           "turkiye": "Turkey", "ceylon": "Sri Lanka", "columbia": "Sri Lanka", "columbo": "Sri Lanka",
           "bharat": "India"}


def rows():
    """[[code, city, country], ...]; the UAE first."""
    return [[x[:3], x[4:], c] for t in (UAE, WORLD) for c, v in t.items() for x in v.split("|")]
