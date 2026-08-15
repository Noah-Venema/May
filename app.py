from flask import Flask, render_template

app = Flask(__name__)

COMPANY = {
    "name": "May Crew Contracting",
    "tagline": "Craft Your Dream Home With Us",
    "subtagline": "Building Futures Together",
    "location": "Allendale, MI",
    "serves": "Allendale, Grand Haven, and surrounding areas",
    "phone": "(616) 295-3721",
    "email": "maycrew20@gmail.com",
    "contact_name": "Breanna",
}


@app.context_processor
def inject_company():
    """Make company info available to all templates."""
    return {"company": COMPANY}


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/services")
def services():
    return render_template("services.html")


@app.route("/testimonials")
def testimonials():
    return render_template("testimonials.html")


@app.route("/contact")
def contact():
    # TODO: build out full Contact page (form, map, etc.) in feature/contact-page
    return render_template("contact.html")


if __name__ == "__main__":
    app.run(debug=True)
