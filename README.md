# St. Francis High School Clubs Directory

A modern web application that displays school clubs and enables instant club joining with email notifications to club leaders. Built with FastAPI and designed for Vercel deployment.

## Features

- 🏫 **Dynamic Club Directory**: All club information is pulled from Google Sheets
- ✉️ **Instant Club Joining**: Students enter email once and join clubs with one click
- 📧 **Email Notifications**: Club leaders receive automatic notifications when students join
- 📱 **Responsive Design**: Beautiful, mobile-friendly interface
- 🔐 **Secure Authentication**: Google Sheets API with service account
- 🚀 **Vercel Ready**: Optimized for serverless deployment
- 📊 **Real-time Data**: Updates automatically when Google Sheet changes

## How It Works

### For Students:
1. Enter your email address in the input field (saved automatically for future visits)
2. Browse available clubs and their descriptions
3. Click "Join Now" on any club you're interested in
4. The club leader receives an instant email notification with your contact info

### For Club Leaders:
1. Receive email notifications when students express interest in your club
2. Follow up directly with interested students via email
3. Manage your club information through the Google Sheet

## Tech Stack

- **Backend**: FastAPI (Python)
- **Frontend**: HTML, CSS, JavaScript
- **Database**: Google Sheets API
- **Email**: SMTP (Gmail/other email providers)
- **Deployment**: Vercel
- **Authentication**: Google Service Account

## Setup Instructions

### 1. Google Sheets Setup

1. **Create a Google Sheet** with the following columns:
   - **Column A**: Club Name
   - **Column B**: Description
   - **Column C**: Google Form Link (optional fallback)
   - **Column D**: Club Leader Email *(NEW)*

Example:
```
Club Name          | Description                    | Form Link        | Leader Email
THE SHIELD         | Literary Magazine             | https://forms... | editor@school.edu
Photography Club   | Learn photography             | https://forms... | photo@school.edu
Science Club       | Explore science experiments   | https://forms... | science@school.edu
```

2. **Enable Google Sheets API**:
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Create a new project or select existing one
   - Enable the Google Sheets API
   - Create a Service Account
   - Download the JSON credentials file

3. **Share the Google Sheet**:
   - Share your Google Sheet with the service account email (found in the JSON file)
   - Give it "Viewer" access

### 2. Environment Variables

You need to set these environment variables in Vercel:

#### Google Sheets Configuration
- **`GOOGLE_CREDENTIALS_JSON`**: The entire content of your Google Service Account JSON file as a string
- **`GOOGLE_SHEET_ID`**: The ID of your Google Sheet (found in the URL)

#### Email Configuration *(NEW)*
- **`SMTP_SERVER`**: SMTP server (e.g., `smtp.gmail.com`)
- **`SMTP_PORT`**: SMTP port (e.g., `587`)
- **`SENDER_EMAIL`**: Email address to send notifications from
- **`SENDER_PASSWORD`**: Email password or app password

### 3. Email Setup (Gmail Example)

1. Enable 2-Factor Authentication on your Gmail account
2. Go to Google Account Settings → Security → 2-Step Verification → App passwords
3. Generate an app password for "Mail"
4. Use this app password (not your regular password) in `SENDER_PASSWORD`

### 4. Local Development

1. **Clone the repository**:
   ```bash
   git clone <your-repo-url>
   cd NEHSclubs
   ```

2. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Set environment variables** (create a `.env` file):
   ```bash
   # Google Sheets
   export GOOGLE_CREDENTIALS_JSON='{"type": "service_account", ...}'
   export GOOGLE_SHEET_ID='your-sheet-id'
   
   # Email Configuration
   export SMTP_SERVER='smtp.gmail.com'
   export SMTP_PORT='587'
   export SENDER_EMAIL='your-email@gmail.com'
   export SENDER_PASSWORD='your-app-password'
   ```

4. **Run the application**:
   ```bash
   python api/index.py
   ```

5. **Open your browser** and go to `http://localhost:8000`

### 5. Vercel Deployment

1. **Install Vercel CLI**:
   ```bash
   npm i -g vercel
   ```

2. **Deploy to Vercel**:
   ```bash
   vercel
   ```

3. **Set environment variables** in Vercel dashboard:
   - Go to your project settings
   - Navigate to Environment Variables
   - Add all required variables (Google Sheets + Email configuration)

4. **Redeploy** after setting environment variables:
   ```bash
   vercel --prod
   ```

## API Endpoints

- `GET /` - Frontend HTML page with email input and club directory
- `GET /clubs` - JSON API returning all clubs with leader emails
- `POST /join-club` - Handle club join requests and send notifications
- `GET /debug` - Debug configuration endpoint

## Email Notification System

When a student joins a club, the system:

1. Validates the student's email address
2. Looks up the club leader's email from the Google Sheet
3. Sends a professional notification email to the club leader
4. Provides feedback to the student about the successful submission

**Sample notification email:**
```
Subject: New Student Interest in [Club Name]

Dear Club Leader,

A student has expressed interest in joining [Club Name]!

Student Email: student@example.com

Please reach out to them to provide more information about your club and next steps for joining.

Best regards,
St. Francis High School Clubs Directory
```

## Security Notes

- The service account only has read access to the Google Sheet
- Email credentials are stored securely in environment variables
- Student emails are not stored permanently (only used for notifications)
- All API endpoints use proper error handling and validation
- CORS is configured for secure cross-origin requests

## Troubleshooting

### Common Issues

1. **"Google credentials not configured"**
   - Check that `GOOGLE_CREDENTIALS_JSON` is set correctly
   - Ensure the JSON is valid and complete

2. **"Email credentials not configured"**
   - Verify `SENDER_EMAIL` and `SENDER_PASSWORD` are set
   - For Gmail, ensure you're using an App Password, not your regular password

3. **"Google Sheets API error"**
   - Verify the Google Sheet is shared with the service account email
   - Check that Google Sheets API is enabled in your project

4. **"Club leader email not configured"**
   - Ensure Column D in your Google Sheet contains valid email addresses
   - Check that the sheet has data in all four columns

5. **"No clubs found"**
   - Ensure your Google Sheet has data in columns A-D
   - Check that the sheet ID is correct

6. **Email delivery issues**
   - Verify SMTP settings are correct for your email provider
   - Check spam folders for notification emails
   - Ensure the sender email account has proper permissions

### Testing Locally

You can test the system locally by:

1. Setting up all environment variables
2. Running the application
3. Checking the `/clubs` endpoint returns data with leader emails
4. Testing the `/join-club` endpoint with a sample request
5. Verifying emails are sent successfully

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test locally (including email functionality)
5. Submit a pull request

## License

This project is open source and available under the [MIT License](LICENSE).

## Support

If you encounter any issues or have questions:

1. Check the troubleshooting section above
2. Review the Google Sheets API documentation
3. Check your email provider's SMTP documentation
4. Review Vercel deployment logs
5. Open an issue in the repository

---

**Note**: This application is designed for educational purposes and should be used in accordance with your school's policies, Google's terms of service, and your email provider's policies.