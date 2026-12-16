class ClassroomDetailPage {
  constructor(page) {
    this.page = page;
    this.editButton = page.getByRole('button', { name: 'Edit Classroom' });
    this.startConferenceButton = page.getByRole('button', { name: 'Start Conference' });
    this.callScreenHeading = page.getByRole('heading', { name: 'Details' });
    this.endConferenceButton = page.getByRole('button', { name: 'End Conference' });
  }

  studentListItem(studentName) {
    return this.page.locator('.MuiListItem-root').filter({ has: this.page.getByText(studentName, { exact: true }) });
  }

  studentCheckbox(studentName) {
    return this.studentListItem(studentName).getByRole('checkbox');
  }

  async toggleStudent(studentName) {
    await this.studentListItem(studentName).click();
  }

  async startConference() {
    await this.startConferenceButton.click();
  }
}

module.exports = { ClassroomDetailPage };
