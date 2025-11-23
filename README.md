# Shellkode Inventory - AWS Resource Inventory Web Application

This project is a web application that allows users to generate comprehensive AWS resource inventory reports without logging into the AWS console. Users can input their AWS access key and secret key to run the inventory script in the background and download the generated reports in multiple formats (Excel, JSON, HTML).

## Project Structure

```
aws-inventory-webapp
├── backend
│   ├── inventory.py        # Main logic for collecting AWS inventory data
│   ├── app.py              # Entry point for the backend web application
│   ├── requirements.txt     # Python dependencies for the backend
│   └── utils.py            # Utility functions for AWS credential validation and data formatting
├── frontend
│   ├── templates
│   │   ├── index.html      # Main HTML template for user input
│   │   └── report.html     # HTML template for displaying the AWS inventory report
│   └── static
│       ├── css
│       │   └── styles.css   # CSS styles for the web application
│       └── js
│           └── app.js      # JavaScript code for handling user interactions
├── .gitignore              # Files and directories to ignore by Git
└── README.md               # Documentation for the project
```

## Setup Instructions

1. **Clone the repository**:
   ```
   git clone <repository-url>
   cd aws-inventory-webapp
   ```

2. **Set up a virtual environment** (optional but recommended):
   ```
   python -m venv venv
   source venv/bin/activate  # On Windows use `venv\Scripts\activate`
   ```

3. **Install the required dependencies**:
   ```
   pip install -r backend/requirements.txt
   ```

4. **Run the application**:
   ```
   python backend/app.py
   ```

5. **Access the web application**:
   Open your web browser and navigate to `http://localhost:5000`.

## Usage Guidelines

1. **Access the Web Application**: Open your web browser and navigate to `http://localhost:5000`.

2. **Enter AWS Credentials**: 
   - Enter your AWS Access Key ID in the first field
   - Enter your AWS Secret Access Key in the second field
   - Click "Generate Report" to start the inventory generation process

3. **Wait for Processing**: 
   - The inventory generation runs in the background and may take several minutes depending on the number of resources
   - A loading indicator will show the progress

4. **Download Reports**: 
   - Once the report is generated, you'll see download buttons for:
     - **Excel** (.xlsx) - Spreadsheet format with multiple sheets
     - **JSON** (.json) - Structured data format
     - **HTML** (.html) - Web-friendly formatted report

## Features

- ✅ No AWS Console login required - just provide credentials
- ✅ Background processing - inventory runs asynchronously
- ✅ Multiple output formats - Excel, JSON, and HTML
- ✅ Service-wise resource reporting
- ✅ Cross-region inventory collection
- ✅ Modern, responsive UI

## Security Note

⚠️ **Important**: This application requires AWS credentials. Make sure to:
- Use IAM credentials with minimal required permissions
- Never commit credentials to version control
- Run this application in a secure environment
- Consider using temporary credentials or IAM roles when possible

## Contributing

Contributions are welcome! Please submit a pull request or open an issue for any enhancements or bug fixes.

## License

This project is licensed under the MIT License. See the LICENSE file for more details.