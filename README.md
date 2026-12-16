# IntelliPool – Advanced Carpooling System

## Run locally
1. Extract the ZIP.
2. Open a terminal in the project folder.
3. Create/activate a virtual environment (recommended).
4. Install dependencies: `pip install -r requirements.txt`
5. Optional: set `SECRET_KEY` and `GOOGLE_MAPS_API_KEY` environment variables.
6. Run: `python app.py`
7. Open `http://127.0.0.1:5000`.

Default administrator login (change immediately):
- Email: `admin@carpool.com`
- Password: `Admin@123`

## Advanced additions
- Driver-configured maximum detour distance and departure flexibility.
- Passenger filters for maximum detour and departure-time tolerance.
- Matching considers both the driver's and passenger's tolerance limits.
- Booking records retain passenger departure preference and time difference.
- Dashboard trip intelligence reports booking requests, accepted seats, average detour and average departure-time gap per offered ride.
- Passenger trip summary reports unique rides, accepted seats and average detour.
- SQLite schema migration adds new fields to an existing database without deleting existing user, ride or booking records.

## Important calculation note
The detour distance remains an estimate based on the route waypoints entered in the ride. It is not a live road-network calculation. For accurate road detours, connect a routing service (for example, Google Routes API) and calculate the extra road distance between the driver's original route and the pickup/drop-off path. Departure matching uses the absolute difference between the driver's published departure and the passenger's preferred departure.

## Security/configuration
- The Google Maps API key is no longer hard-coded; configure `GOOGLE_MAPS_API_KEY` in the environment if map autocomplete is used.
- Set a strong random `SECRET_KEY` before deployment.
- The built-in wallet is a demo ledger, not a real payment gateway.


## Email notifications

IntelliPool can send two automatic emails to the rider/passenger using the email address on their registered account:

1. **Booking request received:** sent after the booking request is saved. The email clearly says the request is pending driver approval.
2. **Booking accepted:** sent after the driver accepts the request and the booking is committed as confirmed.

Email is optional. Without SMTP settings, booking operations still work normally and the app displays a warning that the email could not be sent. Email delivery failures do not undo a saved booking or acceptance.

### Configure Gmail SMTP

1. Enable 2-Step Verification on the sending Gmail account.
2. Generate a Google App Password (do not use your normal Gmail password).
3. Copy `.env.example` to `.env` and enter the SMTP settings. The app loads the local `.env` file automatically through `python-dotenv`; on a hosting provider, configure the same values in its environment-variable settings.
4. For Gmail, use `smtp.gmail.com`, port `587`, TLS enabled, and your Gmail App Password.
5. Restart the Flask application and test with a rider account whose email address you can access.

Never commit real SMTP credentials or app passwords to source control. Use a dedicated sender mailbox for production.

## Ride management updates
- Drivers can open **My offered rides** to view all published trips and edit or remove eligible rides.
- Editing a ride is blocked when it already has accepted or completed bookings. Pending requests tied to the old trip details are cancelled automatically after an edit.
- Deleting a ride uses a soft-delete (`status='cancelled'`) so booking and payment history remains available. Pending requests are cancelled; rides with accepted/completed bookings cannot be deleted.
- Passengers can cancel their own booking request while it is still **pending** (before driver acceptance). Accepted, completed, rejected, or already-cancelled bookings cannot be cancelled through this action.
- Ride and booking management screens use the existing responsive IntelliPool theme and include confirmation prompts for destructive actions.
