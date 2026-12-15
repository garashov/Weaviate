
# --------------------------------------
# Rich sample data (used across scripts)
# --------------------------------------
# Schema fields used in the demo collection:
#   content      TEXT
#   genre        TEXT
#   tags         TEXT[]   (list)
#   year         INT
#   rating       NUMBER   (float)
#   is_featured  BOOL
#   published_at DATE

SAMPLE_DOCUMENTS = [
    {
        "content": "The latest iPhone model comes with impressive features and a powerful camera.",
        "genre": "technology",
        "tags": ["apple", "smartphone", "hardware"],
        "year": 2024,
        "rating": 4.7,
        "is_featured": True,
        "published_at": "2024-09-20",
    },
    {
        "content": "Exploring the beautiful beaches and vibrant culture of Bali is a dream for many travelers.",
        "genre": "travel",
        "tags": ["bali", "beach", "culture", "indonesia"],
        "year": 2023,
        "rating": 4.9,
        "is_featured": True,
        "published_at": "2023-06-15",
    },
    {
        "content": "Einstein's theory of relativity revolutionized our understanding of space and time.",
        "genre": "science",
        "tags": ["physics", "einstein", "relativity"],
        "year": 2022,
        "rating": 4.8,
        "is_featured": False,
        "published_at": "2022-03-10",
    },
    {
        "content": "Traditional Italian pizza is famous for its thin crust, fresh ingredients, and wood-fired ovens.",
        "genre": "food",
        "tags": ["pizza", "italy", "cuisine"],
        "year": 2023,
        "rating": 4.5,
        "is_featured": False,
        "published_at": "2023-11-01",
    },
    {
        "content": "The American Revolution had a profound impact on the birth of the United States as a nation.",
        "genre": "history",
        "tags": ["usa", "revolution", "politics"],
        "year": 2021,
        "rating": 4.3,
        "is_featured": False,
        "published_at": "2021-07-04",
    },
    {
        "content": "Regular exercise and a balanced diet are essential for maintaining good physical health.",
        "genre": "fitness",
        "tags": ["health", "exercise", "diet"],
        "year": 2024,
        "rating": 4.6,
        "is_featured": True,
        "published_at": "2024-01-15",
    },
    {
        "content": "Leonardo da Vinci's Mona Lisa is considered one of the most iconic paintings in art history.",
        "genre": "art",
        "tags": ["davinci", "painting", "renaissance"],
        "year": 2022,
        "rating": 5.0,
        "is_featured": True,
        "published_at": "2022-08-22",
    },
    {
        "content": "Climate change poses a significant threat to the planet's ecosystems and biodiversity.",
        "genre": "environment",
        "tags": ["climate", "ecology", "sustainability"],
        "year": 2024,
        "rating": 4.4,
        "is_featured": True,
        "published_at": "2024-04-22",
    },
    {
        "content": "Startup companies often face challenges in securing funding and scaling their operations.",
        "genre": "business",
        "tags": ["startup", "funding", "entrepreneurship"],
        "year": 2023,
        "rating": 4.1,
        "is_featured": False,
        "published_at": "2023-09-30",
    },
    {
        "content": "Beethoven's Symphony No. 9 is celebrated for its powerful choral finale, Ode to Joy.",
        "genre": "music",
        "tags": ["beethoven", "classical", "symphony"],
        "year": 2021,
        "rating": 5.0,
        "is_featured": True,
        "published_at": "2021-12-17",
    },
]