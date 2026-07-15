import sys
import os

# Append current directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import engine, Base, SessionLocal
from app.models import Ranger, Zord

def seed_database():
    print("Beginning database seeding...")
    
    # Ensure tables exist
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        # Define Rangers
        rangers_data = [
            {"id": "red_ranger", "name": "Jason Lee Scott", "color": "Red", "status": "active"},
            {"id": "blue_ranger", "name": "Billy Cranston", "color": "Blue", "status": "active"},
            {"id": "black_ranger", "name": "Zack Taylor", "color": "Black", "status": "active"},
            {"id": "yellow_ranger", "name": "Trini Kwan", "color": "Yellow", "status": "active"},
            {"id": "pink_ranger", "name": "Kimberly Hart", "color": "Pink", "status": "active"},
            {"id": "green_ranger", "name": "Tommy Oliver", "color": "Green", "status": "active"}
        ]
        
        # Define Zords aligned to Rangers
        zords_data = [
            {"id": "tyrannosaurus", "name": "Tyrannosaurus Dinozord", "ranger_id": "red_ranger"},
            {"id": "triceratops", "name": "Triceratops Dinozord", "ranger_id": "blue_ranger"},
            {"id": "mastodon", "name": "Mastodon Dinozord", "ranger_id": "black_ranger"},
            {"id": "sabertooth_tiger", "name": "Sabertooth Tiger Dinozord", "ranger_id": "yellow_ranger"},
            {"id": "pterodactyl", "name": "Pterodactyl Dinozord", "ranger_id": "pink_ranger"},
            {"id": "dragonzord", "name": "Dragonzord", "ranger_id": "green_ranger"}
        ]
        
        # Insert Rangers
        for r_info in rangers_data:
            existing_ranger = db.query(Ranger).filter(Ranger.id == r_info["id"]).first()
            if not existing_ranger:
                ranger = Ranger(**r_info)
                db.add(ranger)
                print(f"Adding Ranger: {r_info['id']}")
            else:
                print(f"Ranger {r_info['id']} already exists, skipping.")
                
        db.commit()
        
        # Insert Zords
        for z_info in zords_data:
            existing_zord = db.query(Zord).filter(Zord.id == z_info["id"]).first()
            if not existing_zord:
                zord = Zord(**z_info)
                db.add(zord)
                print(f"Adding Zord: {z_info['id']}")
            else:
                print(f"Zord {z_info['id']} already exists, skipping.")
                
        db.commit()
        print("Database seeded successfully!")
        
    except Exception as e:
        print(f"Seeding error: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
