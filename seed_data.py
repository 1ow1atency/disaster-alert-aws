"""
Demo data for presentations: a flood scenario around Patiala, Punjab.
Run with:  flask --app app seed-demo
Everything here is fictional sample data.
"""
import random
from datetime import timedelta

from aws_lambda.lambda_function import compute_priority
from models import HelpRequest, Incident, Resource, Shelter, Volunteer, db, utcnow

INCIDENTS = [
    # type, severity, place, lat, lng, people, description, status, hours_ago
    ("Flood", "Critical", "Ghaggar river bank, Sanaur", 30.3009, 76.4730, 120,
     "River water has entered homes along the embankment. Families are on rooftops.", "In Progress", 2),
    ("Flood", "High", "Tripuri, Patiala", 30.3497, 76.3830, 40,
     "Knee-deep water on main road, ground floors flooded, elderly need help moving.", "Verified", 4),
    ("Building Collapse", "Critical", "Old city near Qila Mubarak", 30.3290, 76.4010, 8,
     "Part of an old two-storey building collapsed after heavy rain. People may be trapped.", "New", 1),
    ("Fire", "High", "Focal Point industrial area", 30.3610, 76.4180, 0,
     "Short circuit fire in a warehouse due to waterlogging, thick smoke.", "In Progress", 6),
    ("Landslide", "Medium", "Road near Morni Hills", 30.6990, 76.9840, 0,
     "Mud and rocks blocking one lane of the road. Vehicles stuck.", "New", 3),
    ("Flood", "Medium", "Rajpura bypass", 30.4840, 76.5940, 15,
     "Underpass flooded, buses stranded, passengers waiting.", "Verified", 9),
    ("Road Accident", "Low", "Bhadson road", 30.3420, 76.3290, 2,
     "Car skidded into a ditch due to waterlogging, minor injuries.", "Resolved", 20),
    ("Flood", "High", "Samana town", 30.1530, 76.1930, 60,
     "Drain overflow, water rising in residential colonies.", "New", 0.5),
    ("Other", "Low", "Model Town, Patiala", 30.3380, 76.3720, 0,
     "Fallen electricity pole on the street. Area cordoned off by residents.", "Verified", 12),
]

SHELTERS = [
    ("Govt. Mohindra College Hall", "The Mall, Patiala", 30.3330, 76.3990, 300, 214,
     "98140 11111", "Food, Drinking water, Medical", "Open"),
    ("Punjabi University Sports Complex", "Urban Estate Phase 2, Patiala", 30.3590, 76.4510, 500, 136,
     "98140 22222", "Food, Medical, Blankets, Charging points", "Open"),
    ("Gurdwara Dukhniwaran Sahib Hall", "Near Lahori Gate, Patiala", 30.3290, 76.4060, 250, 250,
     "98140 33333", "Langar, Drinking water", "Full"),
    ("Rajpura Senior Secondary School", "Rajpura Town", 30.4810, 76.5930, 180, 62,
     "98140 44444", "Food, Drinking water", "Open"),
]

VOLUNTEERS = [
    ("Harpreet Kaur", "98765 10001", "First aid, Nursing", "Patiala city", "Deployed"),
    ("Gurjot Singh", "98765 10002", "Swimming, Boat handling", "Sanaur", "Deployed"),
    ("Aman Verma", "98765 10003", "Driving, Logistics", "Rajpura", "Available"),
    ("Simran Gill", "98765 10004", "Cooking, Food distribution", "Patiala city", "Available"),
    ("Rohit Sharma", "98765 10005", "Electrician", "Focal Point", "Available"),
    ("Navneet Kaur", "98765 10006", "Counselling, First aid", "Samana", "Unavailable"),
    ("Jaskaran Brar", "98765 10007", "Swimming, Rescue", "Ghaggar belt", "Available"),
]

RESOURCES = [
    ("Food packets", "Food", 1200, "packets", 500, "District warehouse"),
    ("Drinking water", "Drinking Water", 380, "20 L cans", 400, "District warehouse"),
    ("First aid kits", "Medical", 45, "kits", 30, "Civil Hospital store"),
    ("ORS sachets", "Medical", 900, "sachets", 300, "Civil Hospital store"),
    ("Life jackets", "Rescue Equipment", 18, "pieces", 25, "Fire station, Patiala"),
    ("Inflatable boats", "Rescue Equipment", 4, "boats", 2, "NDRF camp"),
    ("Blankets", "Clothing & Blankets", 650, "pieces", 200, "Red Cross office"),
    ("Tarpaulin sheets", "Shelter Supplies", 90, "sheets", 100, "Red Cross office"),
]

HELP = [
    ("Balwinder Singh", "98880 20001", "Rescue", "Critical", 6, "Sanaur, near water tank",
     30.2990, 76.4710, "Water is at the first floor. Two children and an elderly woman.", "Assigned"),
    ("Sunita Devi", "98880 20002", "Medical Help", "High", 1, "Tripuri, street 4",
     30.3510, 76.3850, "Diabetic patient needs insulin, roads blocked.", "Pending"),
    ("Mohammad Iqbal", "98880 20003", "Food & Water", "Medium", 12, "Samana, ward 7",
     30.1550, 76.1950, "No drinking water since yesterday for 3 families.", "Pending"),
    ("Kulwant Kaur", "98880 20004", "Evacuation", "High", 4, "Rajpura bypass colony",
     30.4860, 76.5960, "Need transport to a shelter, one person uses a wheelchair.", "Pending"),
    ("Deepak Kumar", "98880 20005", "Shelter", "Low", 3, "Model Town",
     30.3390, 76.3740, "House damp and unsafe, need a place for two nights.", "Fulfilled"),
]


def seed():
    if Incident.query.count() > 0:
        return "Demo data already exists - nothing added."
    now = utcnow()
    vols = []
    for name, phone, skills, area, avail in VOLUNTEERS:
        v = Volunteer(name=name, phone=phone, skills=skills, area=area, availability=avail)
        db.session.add(v)
        vols.append(v)
    db.session.flush()

    for t, sev, place, lat, lng, people, desc, status, hours in INCIDENTS:
        score, label = compute_priority(t, sev, people)
        when = now - timedelta(hours=hours)
        db.session.add(Incident(
            incident_type=t, severity=sev, location_text=place, latitude=lat, longitude=lng,
            people_affected=people, description=desc, status=status, priority_score=score,
            priority_label=label, processed_by="seed", reporter_name="Demo reporter",
            reporter_phone="99999 00000", created_at=when, updated_at=when,
            assigned_volunteer_id=vols[1].id if place.startswith("Ghaggar") else
            (vols[0].id if "Tripuri" in place else None)))

    # A few extra low-key reports spread across the day so the timeline has a shape
    rng = random.Random(7)
    for h in range(3, 23, 2):
        sev = rng.choice(["Low", "Medium"])
        score, label = compute_priority("Flood", sev, 0)
        when = now - timedelta(hours=h, minutes=rng.randint(0, 50))
        db.session.add(Incident(
            incident_type="Flood", severity=sev, location_text="Patiala outskirts",
            latitude=30.33 + rng.uniform(-0.06, 0.06), longitude=76.40 + rng.uniform(-0.08, 0.08),
            people_affected=0, description="Waterlogging reported on the road.", status="Resolved",
            priority_score=score, priority_label=label, processed_by="seed",
            created_at=when, updated_at=when))

    for name, addr, lat, lng, cap, occ, phone, fac, status in SHELTERS:
        db.session.add(Shelter(name=name, address=addr, latitude=lat, longitude=lng,
                               capacity=cap, occupancy=occ, contact_phone=phone,
                               facilities=fac, status=status))
    for name, cat, qty, unit, minq, loc in RESOURCES:
        db.session.add(Resource(name=name, category=cat, quantity=qty, unit=unit,
                                min_quantity=minq, location=loc))
    for i, (name, phone, need, urg, n, place, lat, lng, desc, status) in enumerate(HELP):
        when = now - timedelta(hours=i * 2 + 1)
        db.session.add(HelpRequest(
            name=name, phone=phone, need_type=need, urgency=urg, people_count=n,
            location_text=place, latitude=lat, longitude=lng, description=desc, status=status,
            assigned_volunteer_id=vols[6].id if status == "Assigned" else None,
            created_at=when, updated_at=when))
    db.session.commit()
    return "Demo data added: incidents, shelters, volunteers, resources and help requests."
