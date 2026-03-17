import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_apscheduler import APScheduler

load_dotenv()

app = Flask(__name__, static_folder="static", static_url_path="")
app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///reels.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.getenv("UPLOAD_FOLDER", "uploads")
app.config["MAX_CONTENT_LENGTH"] = int(
    os.getenv("MAX_CONTENT_LENGTH", 104857600)
)

CORS(app)
db = SQLAlchemy(app)
scheduler = APScheduler()
scheduler.init_app(app)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class Reel(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    caption = db.Column(db.Text, nullable=False)
    hashtags = db.Column(db.Text, default="")
    video_path = db.Column(db.String(500), default="")
    thumbnail_path = db.Column(db.String(500), default="")
    status = db.Column(
        db.String(20), default="draft"
    )  # draft, scheduled, published, failed
    scheduled_time = db.Column(db.DateTime, nullable=True)
    published_time = db.Column(db.DateTime, nullable=True)
    instagram_media_id = db.Column(db.String(100), default="")
    engagement_likes = db.Column(db.Integer, default=0)
    engagement_comments = db.Column(db.Integer, default=0)
    engagement_shares = db.Column(db.Integer, default=0)
    engagement_views = db.Column(db.Integer, default=0)
    content_category = db.Column(db.String(100), default="")
    hook_text = db.Column(db.String(300), default="")
    cta_text = db.Column(db.String(300), default="")
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class ContentIdea(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(100), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, default="")
    hook = db.Column(db.String(300), default="")
    script = db.Column(db.Text, default="")
    hashtags = db.Column(db.Text, default="")
    used = db.Column(db.Boolean, default=False)
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc)
    )


# ---------------------------------------------------------------------------
# Instagram Graph API integration
# ---------------------------------------------------------------------------
import requests as http_requests

INSTAGRAM_API_BASE = "https://graph.facebook.com/v21.0"


def get_ig_credentials():
    return {
        "access_token": os.getenv("INSTAGRAM_ACCESS_TOKEN", ""),
        "account_id": os.getenv("INSTAGRAM_BUSINESS_ACCOUNT_ID", ""),
    }


def publish_reel_to_instagram(reel):
    """Publish a reel to Instagram using the Graph API (container-based flow)."""
    creds = get_ig_credentials()
    if not creds["access_token"] or not creds["account_id"]:
        return {"success": False, "error": "Instagram credentials not configured"}

    try:
        # Step 1: Create a media container for the reel
        container_url = f"{INSTAGRAM_API_BASE}/{creds['account_id']}/media"
        caption = f"{reel.caption}\n\n{reel.hashtags}"
        container_params = {
            "media_type": "REELS",
            "video_url": reel.video_path,
            "caption": caption,
            "access_token": creds["access_token"],
        }
        if reel.thumbnail_path:
            container_params["cover_url"] = reel.thumbnail_path

        resp = http_requests.post(container_url, data=container_params, timeout=60)
        resp.raise_for_status()
        container_id = resp.json().get("id")

        if not container_id:
            return {"success": False, "error": "Failed to create media container"}

        # Step 2: Publish the container
        publish_url = f"{INSTAGRAM_API_BASE}/{creds['account_id']}/media_publish"
        publish_params = {
            "creation_id": container_id,
            "access_token": creds["access_token"],
        }
        pub_resp = http_requests.post(publish_url, data=publish_params, timeout=60)
        pub_resp.raise_for_status()
        media_id = pub_resp.json().get("id")

        return {"success": True, "media_id": media_id}

    except http_requests.RequestException as e:
        return {"success": False, "error": str(e)}


def fetch_reel_insights(media_id):
    """Fetch engagement metrics for a published reel."""
    creds = get_ig_credentials()
    if not creds["access_token"] or not media_id:
        return {}

    try:
        url = f"{INSTAGRAM_API_BASE}/{media_id}/insights"
        params = {
            "metric": "plays,likes,comments,shares,reach,saved",
            "access_token": creds["access_token"],
        }
        resp = http_requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json().get("data", [])
        metrics = {}
        for item in data:
            metrics[item["name"]] = item["values"][0]["value"]
        return metrics
    except http_requests.RequestException:
        return {}


# ---------------------------------------------------------------------------
# AI Content generation
# ---------------------------------------------------------------------------
NICHE_CATEGORIES = [
    "Upskilling & Learning",
    "Soft Skills AI Can't Replace",
    "Career Pivot Strategies",
    "AI Tools Mastery",
    "Personal Branding",
    "Creative Thinking",
    "Leadership & Management",
    "Emotional Intelligence",
    "Networking & Relationships",
    "Entrepreneurship & Side Hustles",
]

CONTENT_TEMPLATES = [
    {
        "category": "Upskilling & Learning",
        "ideas": [
            {
                "title": "5 Skills That Will Be Worth More Than a Degree in 2026",
                "hook": "Your degree won't save you. These 5 skills will.",
                "script": "Hook: Your degree won't save you from AI replacement.\n\nPoint 1: Prompt Engineering - Learn to speak AI's language\nPoint 2: Data Literacy - Understand what the numbers mean\nPoint 3: Systems Thinking - See the big picture AI can't\nPoint 4: Cross-functional collaboration - Bridge the gaps\nPoint 5: Adaptability - The meta-skill of the century\n\nCTA: Follow for daily AI-proof career tips!",
                "hashtags": "#AIProof #FutureSkills #CareerGrowth #AI #SkillsGap #Learning #Upskilling #TechCareer #FutureOfWork #CareerTips",
            },
            {
                "title": "Learn This ONE Skill Before AI Takes Your Job",
                "hook": "AI is coming for your job. But not if you learn this.",
                "script": "Hook: AI is coming for your job. But not if you learn THIS.\n\nThe skill? Strategic problem-solving.\n\nAI can process data, but it can't:\n- Define WHICH problems matter\n- Navigate office politics to get buy-in\n- Adapt solutions when context changes\n- Connect dots across departments\n\nHow to build it:\n1. Volunteer for cross-team projects\n2. Study frameworks (First Principles, MECE)\n3. Practice with real business cases\n\nCTA: Save this and start today!",
                "hashtags": "#ProblemSolving #AIProof #CareerAdvice #FutureOfWork #SkillBuilding #AI #Automation #JobSecurity #ProfessionalGrowth #Strategy",
            },
        ],
    },
    {
        "category": "Soft Skills AI Can't Replace",
        "ideas": [
            {
                "title": "Why Your Boss Will Never Replace You With AI (If You Do This)",
                "hook": "Your boss thought about replacing you with AI. Here's why they didn't.",
                "script": "Hook: Your boss thought about replacing you with AI.\n\nHere's why they changed their mind:\n\nYou bring EMOTIONAL INTELLIGENCE.\n\n- You read the room in meetings\n- You know when a client is about to churn\n- You handle the difficult conversations\n- You motivate the team when morale drops\n- You build trust that closes deals\n\nAI can analyze sentiment. It CAN'T feel it.\n\nDouble down on your human superpowers.\n\nCTA: Share this with someone who needs to hear it!",
                "hashtags": "#EmotionalIntelligence #SoftSkills #AIvsHumans #Leadership #CareerGrowth #HumanSkills #FutureProof #WorkplaceTips #ProfessionalDev #AIProof",
            },
            {
                "title": "The 3-Second Test: Are You Replaceable by AI?",
                "hook": "Take this 3-second test to find out if AI can replace you.",
                "script": "Hook: 3-second test — can AI replace you?\n\nAnswer this: Does your job require you to...\n\n1. Persuade someone to change their mind? AI can't do that.\n2. Build a relationship from scratch? AI can't do that.\n3. Navigate ambiguity with no clear answer? AI can't do that.\n\nIf you said YES to any of these, you're NOT easily replaceable.\n\nBUT — you still need to level up.\n\nThe people who get replaced are the ones who STOP growing.\n\nCTA: Follow for more AI-proof career strategies!",
                "hashtags": "#AIReplacement #CareerTest #FutureProof #SoftSkills #AIProof #CareerStrategy #JobSecurity #HumanSkills #WorkTips #GrowthMindset",
            },
        ],
    },
    {
        "category": "AI Tools Mastery",
        "ideas": [
            {
                "title": "Stop Fearing AI — Start Using It to 10x Your Output",
                "hook": "You're scared of AI. Your competitor is using it. Guess who wins?",
                "script": "Hook: You're scared of AI. Your competitor is using it.\n\nHere's how to 10x your output with AI:\n\n1. Use ChatGPT as your research assistant\n2. Let Copilot handle your boilerplate code\n3. Use Canva AI for quick designs\n4. Automate reports with Claude\n5. Let AI draft, YOU refine and strategize\n\nThe key: AI handles the WHAT, you handle the WHY.\n\nPeople who use AI > People replaced by AI\n\nCTA: Save this and start using AI TODAY!",
                "hashtags": "#AITools #Productivity #10x #WorkSmarter #AImastery #TechTips #FutureOfWork #Automation #ChatGPT #AIProof",
            },
        ],
    },
    {
        "category": "Personal Branding",
        "ideas": [
            {
                "title": "Build a Personal Brand So Strong AI Can't Compete",
                "hook": "AI can do your job. But it can't be YOU.",
                "script": "Hook: AI can do your job. But it CAN'T be you.\n\nHere's how to build an unreplaceable personal brand:\n\n1. Share your unique perspective online\n2. Document your journey, not just results\n3. Build in public — let people see your process\n4. Create content that shows your thinking\n5. Network like your career depends on it (it does)\n\nAI generates content. But people follow PEOPLE.\n\nYour personal brand is your moat.\n\nCTA: Start building your brand today — follow for more!",
                "hashtags": "#PersonalBranding #AIProof #CareerStrategy #BuildInPublic #ContentCreation #Networking #FutureOfWork #BrandYourself #OnlinePresence #CareerGrowth",
            },
        ],
    },
    {
        "category": "Creative Thinking",
        "ideas": [
            {
                "title": "Why Creative People Will DOMINATE the AI Era",
                "hook": "AI is making everything average. Creativity is the new currency.",
                "script": "Hook: AI is making everything average. Here's your opportunity.\n\nWhen everyone uses AI, output becomes generic.\n\nThe differentiator? CREATIVITY.\n\n- Creative problem solving\n- Original ideas and perspectives\n- Connecting unrelated concepts\n- Storytelling that moves people\n- Design thinking for innovation\n\nHow to build your creative muscle:\n1. Consume content outside your field\n2. Practice brainstorming daily\n3. Collaborate with diverse thinkers\n4. Embrace constraints as fuel\n\nCTA: The future belongs to creators. Follow for more!",
                "hashtags": "#Creativity #AIEra #Innovation #CreativeThinking #FutureSkills #DesignThinking #AIProof #Storytelling #OriginalThinking #CreativeProcess",
            },
        ],
    },
    {
        "category": "Career Pivot Strategies",
        "ideas": [
            {
                "title": "Your Job Will Change in 2 Years. Here's How to Prepare NOW",
                "hook": "In 2 years, your job won't look the same. Are you ready?",
                "script": "Hook: Your job in 2 years looks NOTHING like today.\n\nHere's how to prepare:\n\n1. Audit your skills — which ones can AI do?\n2. Identify your HUMAN edge\n3. Start learning AI tools in your field\n4. Build relationships across departments\n5. Create a side project that showcases new skills\n6. Stay informed on industry AI trends\n\nThe people who prepare NOW will thrive.\nThe people who wait will scramble.\n\nCTA: Don't wait — start your audit today. Save this post!",
                "hashtags": "#CareerPivot #FutureOfWork #AIPrep #CareerPlanning #SkillAudit #JobTransition #AIReady #CareerChange #ProactiveCareer #AIProof",
            },
        ],
    },
    {
        "category": "Leadership & Management",
        "ideas": [
            {
                "title": "Managers Who Do THIS Will Never Be Replaced by AI",
                "hook": "AI can manage tasks. But it can't lead people. Here's the difference.",
                "script": "Hook: AI manages tasks. It can't lead people.\n\nManagers who are AI-proof do these things:\n\n1. Coach team members through growth\n2. Navigate conflict with empathy\n3. Make judgment calls in gray areas\n4. Inspire and align teams on vision\n5. Build psychological safety\n\nAI can assign tickets and track metrics.\nIt CAN'T make someone feel valued.\n\nThe future of management is MORE human, not less.\n\nCTA: Tag a great leader who does all 5!",
                "hashtags": "#Leadership #Management #AIProof #TeamLeadership #EmotionalIntelligence #FutureOfManagement #PeopleFirst #LeadershipSkills #ManagerTips #HumanLeadership",
            },
        ],
    },
    {
        "category": "Entrepreneurship & Side Hustles",
        "ideas": [
            {
                "title": "Start This AI-Proof Side Hustle Before Everyone Else Does",
                "hook": "While everyone worries about AI, smart people are building THIS.",
                "script": "Hook: While you worry about AI, smart people build side hustles.\n\nThe most AI-proof side hustles:\n\n1. AI Consulting — teach businesses to use AI\n2. Community Building — people pay for belonging\n3. Coaching/Mentoring — AI can't replace lived experience\n4. Content Creation — your unique voice matters\n5. Service businesses — plumbing, electrical, trades\n\nThe pattern? They all require HUMAN trust.\n\nStart with what you know. Package your expertise.\nTest it this weekend.\n\nCTA: Which one are you starting? Comment below!",
                "hashtags": "#SideHustle #AIProof #Entrepreneurship #PassiveIncome #BusinessIdeas #StartupLife #HustleCulture #MakeMoneyOnline #FutureProof #AIConsulting",
            },
        ],
    },
]


def generate_ai_content(category=None, topic=None):
    """Generate content using OpenAI API for the niche."""
    api_key = os.getenv("OPENAI_API_KEY", "")

    if not api_key:
        # Return template-based content when no API key
        return generate_template_content(category)

    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)

        prompt = f"""Create an Instagram Reel script for the niche "How Not to Get Replaced by AI".

Category: {category or 'General'}
{f'Specific topic: {topic}' if topic else ''}

Return a JSON object with these fields:
- title: Catchy reel title (max 100 chars)
- hook: Opening hook to grab attention in first 3 seconds (max 150 chars)
- script: Full reel script with timing notes (30-60 seconds)
- caption: Instagram caption (engaging, with line breaks)
- hashtags: 10-15 relevant hashtags as a single string
- cta: Call-to-action text

Make it punchy, valuable, and shareable. Use short sentences. Create urgency."""

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.8,
        )

        import json

        return json.loads(response.choices[0].message.content)
    except Exception as e:
        app.logger.warning(f"AI generation failed, using templates: {e}")
        return generate_template_content(category)


def generate_template_content(category=None):
    """Fallback content generation from built-in templates."""
    import random

    templates = CONTENT_TEMPLATES
    if category:
        templates = [t for t in templates if t["category"] == category] or templates

    template = random.choice(templates)
    idea = random.choice(template["ideas"])

    return {
        "title": idea["title"],
        "hook": idea["hook"],
        "script": idea["script"],
        "caption": f"{idea['hook']}\n\n{idea['script'].split('CTA:')[0].strip()}\n\n👇 Save this for later!",
        "hashtags": idea["hashtags"],
        "cta": idea["script"].split("CTA:")[-1].strip() if "CTA:" in idea["script"] else "Follow for more!",
        "category": template["category"],
    }


# ---------------------------------------------------------------------------
# Scheduled job: publish reels at their scheduled time
# ---------------------------------------------------------------------------
def check_and_publish_scheduled_reels():
    """Background job to publish reels when their scheduled time arrives."""
    with app.app_context():
        now = datetime.now(timezone.utc)
        pending = Reel.query.filter(
            Reel.status == "scheduled",
            Reel.scheduled_time <= now,
        ).all()

        for reel in pending:
            result = publish_reel_to_instagram(reel)
            if result.get("success"):
                reel.status = "published"
                reel.published_time = now
                reel.instagram_media_id = result.get("media_id", "")
            else:
                reel.status = "failed"
                app.logger.error(
                    f"Failed to publish reel {reel.id}: {result.get('error')}"
                )
            db.session.commit()


scheduler.add_job(
    id="publish_scheduled_reels",
    func=check_and_publish_scheduled_reels,
    trigger="interval",
    minutes=1,
)


# ---------------------------------------------------------------------------
# API Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/reels", methods=["GET"])
def get_reels():
    status = request.args.get("status")
    query = Reel.query
    if status:
        query = query.filter_by(status=status)
    reels = query.order_by(Reel.created_at.desc()).all()
    return jsonify(
        [
            {
                "id": r.id,
                "title": r.title,
                "caption": r.caption,
                "hashtags": r.hashtags,
                "video_path": r.video_path,
                "thumbnail_path": r.thumbnail_path,
                "status": r.status,
                "scheduled_time": r.scheduled_time.isoformat() if r.scheduled_time else None,
                "published_time": r.published_time.isoformat() if r.published_time else None,
                "instagram_media_id": r.instagram_media_id,
                "engagement": {
                    "likes": r.engagement_likes,
                    "comments": r.engagement_comments,
                    "shares": r.engagement_shares,
                    "views": r.engagement_views,
                },
                "content_category": r.content_category,
                "hook_text": r.hook_text,
                "cta_text": r.cta_text,
                "created_at": r.created_at.isoformat(),
            }
            for r in reels
        ]
    )


@app.route("/api/reels", methods=["POST"])
def create_reel():
    data = request.get_json()
    reel = Reel(
        title=data.get("title", ""),
        caption=data.get("caption", ""),
        hashtags=data.get("hashtags", ""),
        video_path=data.get("video_path", ""),
        thumbnail_path=data.get("thumbnail_path", ""),
        status=data.get("status", "draft"),
        content_category=data.get("content_category", ""),
        hook_text=data.get("hook_text", ""),
        cta_text=data.get("cta_text", ""),
    )
    if data.get("scheduled_time"):
        reel.scheduled_time = datetime.fromisoformat(data["scheduled_time"])
        if reel.status == "draft":
            reel.status = "scheduled"

    db.session.add(reel)
    db.session.commit()
    return jsonify({"id": reel.id, "status": reel.status}), 201


@app.route("/api/reels/<int:reel_id>", methods=["PUT"])
def update_reel(reel_id):
    reel = Reel.query.get_or_404(reel_id)
    data = request.get_json()

    for field in [
        "title", "caption", "hashtags", "video_path", "thumbnail_path",
        "status", "content_category", "hook_text", "cta_text",
    ]:
        if field in data:
            setattr(reel, field, data[field])

    if "scheduled_time" in data:
        reel.scheduled_time = (
            datetime.fromisoformat(data["scheduled_time"])
            if data["scheduled_time"]
            else None
        )

    db.session.commit()
    return jsonify({"id": reel.id, "status": reel.status})


@app.route("/api/reels/<int:reel_id>", methods=["DELETE"])
def delete_reel(reel_id):
    reel = Reel.query.get_or_404(reel_id)
    db.session.delete(reel)
    db.session.commit()
    return jsonify({"deleted": True})


@app.route("/api/reels/<int:reel_id>/publish", methods=["POST"])
def publish_reel(reel_id):
    reel = Reel.query.get_or_404(reel_id)
    result = publish_reel_to_instagram(reel)
    if result.get("success"):
        reel.status = "published"
        reel.published_time = datetime.now(timezone.utc)
        reel.instagram_media_id = result.get("media_id", "")
        db.session.commit()
        return jsonify({"success": True, "media_id": result["media_id"]})
    else:
        reel.status = "failed"
        db.session.commit()
        return jsonify({"success": False, "error": result.get("error")}), 400


@app.route("/api/reels/<int:reel_id>/insights", methods=["GET"])
def get_reel_insights(reel_id):
    reel = Reel.query.get_or_404(reel_id)
    if not reel.instagram_media_id:
        return jsonify({"error": "Reel not published yet"}), 400

    metrics = fetch_reel_insights(reel.instagram_media_id)
    if metrics:
        reel.engagement_views = metrics.get("plays", 0)
        reel.engagement_likes = metrics.get("likes", 0)
        reel.engagement_comments = metrics.get("comments", 0)
        reel.engagement_shares = metrics.get("shares", 0)
        db.session.commit()

    return jsonify(metrics)


@app.route("/api/reels/upload", methods=["POST"])
def upload_video():
    if "video" not in request.files:
        return jsonify({"error": "No video file provided"}), 400

    file = request.files["video"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    from werkzeug.utils import secure_filename

    filename = secure_filename(file.filename)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{timestamp}_{filename}"
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(filepath)

    return jsonify({"path": filepath, "filename": filename})


@app.route("/api/generate", methods=["POST"])
def generate_content():
    data = request.get_json() or {}
    category = data.get("category")
    topic = data.get("topic")
    content = generate_ai_content(category=category, topic=topic)
    return jsonify(content)


@app.route("/api/categories", methods=["GET"])
def get_categories():
    return jsonify(NICHE_CATEGORIES)


@app.route("/api/content-ideas", methods=["GET"])
def get_content_ideas():
    ideas = []
    for template in CONTENT_TEMPLATES:
        for idea in template["ideas"]:
            ideas.append(
                {
                    "category": template["category"],
                    "title": idea["title"],
                    "hook": idea["hook"],
                    "hashtags": idea["hashtags"],
                }
            )
    return jsonify(ideas)


@app.route("/api/content-calendar", methods=["GET"])
def get_content_calendar():
    reels = Reel.query.filter(
        Reel.scheduled_time.isnot(None)
    ).order_by(Reel.scheduled_time.asc()).all()

    events = []
    for r in reels:
        events.append(
            {
                "id": r.id,
                "title": r.title,
                "date": r.scheduled_time.isoformat() if r.scheduled_time else None,
                "status": r.status,
                "category": r.content_category,
            }
        )
    return jsonify(events)


@app.route("/api/analytics/overview", methods=["GET"])
def get_analytics_overview():
    total = Reel.query.count()
    published = Reel.query.filter_by(status="published").count()
    scheduled = Reel.query.filter_by(status="scheduled").count()
    drafts = Reel.query.filter_by(status="draft").count()

    published_reels = Reel.query.filter_by(status="published").all()
    total_views = sum(r.engagement_views for r in published_reels)
    total_likes = sum(r.engagement_likes for r in published_reels)
    total_comments = sum(r.engagement_comments for r in published_reels)
    total_shares = sum(r.engagement_shares for r in published_reels)
    avg_engagement = 0
    if published_reels and total_views > 0:
        avg_engagement = round(
            ((total_likes + total_comments + total_shares) / total_views) * 100, 2
        )

    return jsonify(
        {
            "total_reels": total,
            "published": published,
            "scheduled": scheduled,
            "drafts": drafts,
            "total_views": total_views,
            "total_likes": total_likes,
            "total_comments": total_comments,
            "total_shares": total_shares,
            "avg_engagement_rate": avg_engagement,
        }
    )


@app.route("/api/settings", methods=["GET"])
def get_settings():
    creds = get_ig_credentials()
    return jsonify(
        {
            "instagram_connected": bool(creds["access_token"] and creds["account_id"]),
            "ai_enabled": bool(os.getenv("OPENAI_API_KEY")),
            "categories": NICHE_CATEGORIES,
        }
    )


# ---------------------------------------------------------------------------
# Initialize
# ---------------------------------------------------------------------------
with app.app_context():
    db.create_all()

if __name__ == "__main__":
    scheduler.start()
    app.run(debug=True, port=5000)
