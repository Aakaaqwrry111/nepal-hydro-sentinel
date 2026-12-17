"""Operator action table (DRAFT). Member 3 owns the wording: replace with each plant's SOP before real use.
English matches the frontend drawer. Nepali is a machine draft and needs a native speaker's review."""

ORDER = ["INFO", "ADVISORY", "WARNING", "EMERGENCY"]
LEVEL_TO_PRIORITY = {"MODERATE": "ADVISORY", "HIGH": "WARNING", "CRITICAL": "EMERGENCY"}

ACTIONS = {
    ("flood_nowcast", "MODERATE"): ("FLOOD_WATCH", "Step up monitoring at the headworks",
        "Review river level and rainfall every hour and keep the control room on watch.",
        "हेडवर्क्समा निगरानी बढाउनुहोस्", "हरेक घण्टा नदीको सतह र वर्षा हेर्नुहोस् र नियन्त्रण कक्षलाई सतर्क राख्नुहोस्।"),
    ("flood_nowcast", "HIGH"): ("FLOOD_PREPARE", "Prepare flood operations per the plant SOP",
        "Brief shift staff, check spillway and gate readiness, and alert downstream contacts.",
        "आयोजनाको SOP अनुसार बाढी व्यवस्थापनको तयारी गर्नुहोस्", "सिफ्टका कर्मचारीलाई जानकारी दिनुहोस्, स्पिलवे र गेटको तयारी जाँच्नुहोस् र तल्लो तटीय सम्पर्कलाई सूचित गर्नुहोस्।"),
    ("flood_nowcast", "CRITICAL"): ("FLOOD_PROTOCOL", "Start the flood protocol now",
        "Operate gates per the plant SOP, secure the intake and desander, and warn downstream communities.",
        "तुरुन्तै बाढी प्रोटोकल सुरु गर्नुहोस्", "SOP अनुसार गेट सञ्चालन गर्नुहोस्, इन्टेक र डिस्यान्डर सुरक्षित गर्नुहोस् र तल्लो तटीय समुदायलाई सचेत गराउनुहोस्।"),
    ("landslide_72h", "MODERATE"): ("SLOPE_WATCH", "Watch slopes near the penstock and access road",
        "Ask patrols to report new cracks, seepage or debris on slopes above the works.",
        "पेनस्टक र पहुँच सडक नजिकका भिरालो निगरानी गर्नुहोस्", "संरचना माथिका भिरालोमा नयाँ चिरा, पानी चुहावट वा माटो खसेको भए गस्ती टोलीलाई जानकारी दिन भन्नुहोस्।"),
    ("landslide_72h", "HIGH"): ("SLOPE_LIMIT", "Limit work on exposed slopes",
        "Inspect the penstock alignment and headworks slopes, and keep vehicles off unstable sections.",
        "जोखिमयुक्त भिरालोमा काम सीमित गर्नुहोस्", "पेनस्टक मार्ग र हेडवर्क्सका भिरालो निरीक्षण गर्नुहोस् र अस्थिर खण्डमा सवारी नचलाउनुहोस्।"),
    ("landslide_72h", "CRITICAL"): ("SLOPE_EVACUATE", "Pause works on exposed slopes and move people",
        "Move staff out of slide-prone camps, close at-risk roads, and inspect only after the rain eases.",
        "जोखिमयुक्त भिरालोमा काम रोक्नुहोस् र मानिसलाई सार्नुहोस्", "पहिरो जोखिम भएका शिविरबाट कर्मचारी सार्नुहोस्, जोखिमयुक्त सडक बन्द गर्नुहोस् र वर्षा कम भएपछि मात्र निरीक्षण गर्नुहोस्।"),
}


def actions_for(risks: dict) -> list[dict]:
    out = []
    for hz in ("flood_nowcast", "landslide_72h"):
        lv = risks[hz]["level"]
        a = ACTIONS.get((hz, lv))
        if not a:
            continue
        code, t_en, d_en, t_ne, d_ne = a
        out.append({"code": code, "hazard": hz, "priority": LEVEL_TO_PRIORITY[lv],
                    "title_en": t_en, "detail_en": d_en, "title_ne": t_ne, "detail_ne": d_ne})
    return sorted(out, key=lambda x: -ORDER.index(x["priority"]))
