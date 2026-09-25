
from flask import Flask, jsonify


app = Flask(__name__)
@app.route("/gap_point", methods = ["GET"])

# def gap_point(ex, ey):
#     return jsonify({
#         "x": ex,
#         "y": ey
#     })

def gap_point():
    return jsonify({
        "x": 0,
        "y": 1
    })

if __name__ == "__main__":
    app.run(host = '0.0.0.0', port = 5000)