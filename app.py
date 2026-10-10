from flask import Flask, render_template

app = Flask(__name__)

COMPANY = {
    "name": "May Crew Contracting",
    "tagline": "Craft Your Dream Home With Us",
    "subtagline": "Building Futures Together",
    "location": "Allendale, MI",
    "serves": "Allendale, Grand Haven, and surrounding areas",
    "phone": "(616) 430-4452",
    "phone_tel": "+16164304452",  # clean, dialable format for tel: links
    "email": "maycrew20@gmail.com",
    "contact_name": "Breanna",
    "founder": "Josh May",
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
    return render_template("contact.html")


@app.route("/payment")
def payment():
    # NOTE: Payment processing is not yet wired up. This page is UI-only
    # until the business sets up their own Stripe (or other processor)
    # account and shares the necessary API keys/credentials.
    return render_template("payment.html")


if __name__ == "__main__":
    app.run(debug=True)
